import json
from pathlib import Path
import numpy as np
from clone import filters, select
from clone.sound import write
from versetts.clone import RATE, Cloner, pitch

QUIET = 30.
REST = -28.
TONAL = .03
ECHO = -11.
SAME = .4
LONGEST = 60.
ECHOED = "Pogłos najbardziej psuje klonowanie i filtr usuwa tylko jego część. Nagraj bliżej mikrofonu, w pokoju z zasłonami lub ubraniami."
STATES = "dobrze", "uwaga", "zle"

ratio = lambda a, b: 10 * np.log10(((a ** 2).mean() + 1e-12) / ((b ** 2).mean() + 1e-12))


def loudness(x, step=480):
    return np.sqrt((x[:len(x) // step * step].reshape(-1, step) ** 2).mean(1))


def headroom(x):
    e = loudness(x)
    e = e[e > 1e-4 * e.max()]
    return float(20 * np.log10(np.percentile(e, 90) / np.percentile(e, 5)))


def level(x):
    return x * min(.12 / max(np.percentile(loudness(x), 90), 1e-6), .95 / max(np.abs(x).max(), 1e-6))


def flatness(x):
    power = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, 4096)[::2048] * np.hanning(4096)))[:, 12:680] ** 2 + 1e-14
    return float(np.median(np.exp(np.log(power).mean(1)) / power.mean(1)))


def clipped(x):
    return float(100 * (np.abs(x) > .985 * np.abs(x).max()).mean())


def top(x):
    f = np.lib.stride_tricks.sliding_window_view(x, 1024)[::512] * np.hanning(1024)
    power = np.abs(np.fft.rfft(f)) ** 2
    power = 10 * np.log10(np.percentile(power, 95, axis=0) + 1e-14)
    return float(np.flatnonzero(power > power.max() - 65)[-1] * RATE / 1024)


def repair(x, models, tell=lambda *_: None):
    found, gap = [], headroom(x)
    if gap < QUIET + 3:
        tell("muzyka")
        voice = filters.vocals(x, models["music"], threads=models["threads"])
        rest = ratio(x - voice, x)
        if rest > REST and flatness(x - voice) < TONAL:
            better = headroom(voice)
            found.append(dict(wada="muzyka", przed=round(gap, 1), po=round(better, 1), naprawione=better > gap + 2))
            if better > gap + 2:
                x, gap = voice, better
        if gap < QUIET:
            tell("szum")
            quiet = filters.denoised(x, models["noise"], ffmpeg=models["ffmpeg"])
            better = headroom(quiet)
            found.append(dict(wada="szum", przed=round(gap, 1), po=round(better, 1), naprawione=better > gap + 2))
            if better > gap + 2:
                x = quiet
    tell("poglos")
    clear = filters.dry(x)
    echo = ratio(x - clear, x)
    if echo > ECHO:
        found.append(dict(wada="poglos", przed=round(echo, 1), po=round(ratio(clear - filters.dry(clear), clear), 1), naprawione=True))
        x = clear
    return x, found


def alike(x, found, cloner):
    if not found:
        return [], np.zeros(0)
    e = np.stack([cloner.embed(select.cut(x, a, b)) for a, b, _ in found])
    seconds = np.array([b - a for a, b, _ in found])
    near = e @ e.T
    lead = int(((near > SAME) * seconds).sum(1).argmax())
    mine = near[lead] > SAME
    center = (e[mine] * np.sqrt(seconds[mine])[:, None]).sum(0)
    fit = e @ (center / np.linalg.norm(center))
    keep = fit > SAME
    return [f for f, k in zip(found, keep) if k], fit[keep]


def judge(x, raw, speech, defects, foreign, polish):
    points = []

    def point(name, value, good, bearable, advice):
        points.append(dict(nazwa=name, wartosc=value, stan=STATES[0 if good else 1 if bearable else 2], rada="" if good else advice))
    gap, clip, high = headroom(x), clipped(raw), top(raw)
    point("Czysta mowa jednej osoby", f"{speech:.0f} s", speech >= 25, speech >= 10, "Dodaj dłuższe nagranie. Najlepiej 30–60 sekund spokojnej mowy.")
    point("Tło po przygotowaniu", f"{gap:.0f} dB ciszej od mowy", gap >= QUIET, gap >= 20, "Nagraj w cichszym miejscu albo bliżej mikrofonu.")
    point("Przester", f"{clip:.2f}%".replace(".", ","), clip < .05, clip < .5, "Zmniejsz czułość mikrofonu i nagraj jeszcze raz.")
    point("Pasmo", f"do {high / 1000:.0f} kHz", high >= 6500, high >= 5000, "Nagranie jest stłumione, jak z telefonu. Głos wyjdzie ciemniejszy.")
    names = {"muzyka": "Muzyka w tle", "szum": "Szum", "poglos": "Pogłos"}
    for d in defects:
        point(names[d["wada"]], "zmniejszono" if d["wada"] == "poglos" else "usunięto" if d["naprawione"] else "nie udało się usunąć", False, d["naprawione"], ECHOED if d["wada"] == "poglos" else "Filtr mógł lekko zmienić barwę. Bez tej wady głos wyjdzie lepiej.")
    if foreign > .3:
        point("Możliwa druga osoba", f"pominięto {foreign:.1f} s".replace(".", ","), foreign < .15 * speech, True, "Posłuchaj próbki i sprawdź, czy został w niej właściwy głos.")
    if polish < .5:
        point("Język", "nie wygląda na polski", False, False, "Głos uczy się z polskiej mowy.")
    return points, STATES[max(STATES.index(p["stan"]) for p in points)]


def prepare(raw, folder, models, listener, tell=lambda *_: None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    x, defects = repair(raw, models, tell)
    x = x * min(1, .95 / max(np.abs(x).max(), 1e-6))
    tell("slowa")
    heard = listener(x, words=True)
    tell("fragmenty")
    busy = select.intruders(x, filters.session(models["segments"]))
    found, fit = alike(x, select.fragments(x, heard["words"], None, busy=busy), Cloner(models["base"]))
    voiced = pitch(x) > 0
    foreign = sum(voiced[int(max(0, a) * 100):int(b * 100)].sum() for a, b in busy) / 100
    order, total, chosen = np.argsort(-fit), 0., []
    for i in order:
        if total < LONGEST:
            chosen.append(int(i))
            total += found[i][1] - found[i][0]
    if total < 3 or heard["polish"] < .1:
        reason = ("Nagranie nie wygląda na polską mowę." if heard["polish"] < .1 else
                  "Za mało wyraźnej mowy jednej osoby. Potrzeba co najmniej 3 sekund, najlepiej 30–60.")
        points, _ = judge(x, raw, total, defects, foreign, heard["polish"])
        report = dict(ocena="zle", punkty=points, wady=defects, mozna=False, powod=reason, tekst=heard["text"])
    else:
        rows = select.save(folder / "fragmenty", x, [found[i] for i in sorted(chosen)])
        place = {i: k for k, i in enumerate(sorted(chosen))}
        best = [i for i in chosen if 4 < found[i][1] - found[i][0] < 15][:4] or sorted(chosen, key=lambda i: found[i][0] - found[i][1])[:4]
        (folder / "wzorce.json").write_text(json.dumps([rows[place[i]] for i in best], ensure_ascii=False))
        points, state = judge(x, raw, total, defects, foreign, heard["polish"])
        gap = np.zeros(RATE // 3, np.float32)
        write(folder / "probka.wav", level(np.concatenate([y for i in sorted(chosen) for y in (select.cut(x, *found[i][:2]), gap)])))
        report = dict(ocena=state, punkty=points, wady=defects, mozna=True, powod="", tekst=" ".join(found[i][2] for i in sorted(chosen)), sekundy=round(total, 1), fragmenty=len(chosen))
    write(folder / "oryginal.wav", level(raw))
    (folder / "raport.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    return report
