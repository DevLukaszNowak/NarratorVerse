import re

LETTER = r'[^\W\d_]'
GAP = r"(?:[ \t\n]*(?:\.{2,}|[,.!?…–—-])+[ \t\n]*|[ \t\n]+)"
VOWELS = frozenset('aąeęioóuyáéíúü')
ONE_LETTER_WORDS = frozenset('aiouwz')
SOUNDS = frozenset('ha hah haha he hehe hi hihi ho hoho cha chacha chi hę puk bum bam bang boom bla blah la na tra pim pam ding dong knock tick tock tik tak-tak beep bip pip hau miau woof meow pif paf klik click ta dum tup pu ble stuk kap cyk trach łup bęc ciach szu hop kra kwa ko mu be me i-ha pst ćwir'.split())
PREFIXES = frozenset('re co de pre pro un bi di in tri non sub nad pod anty eks ex pra prze naj wy za arcy super mini maxi auto'.split())

STUTTERED = frozenset('we to nie ja co the he she it no że ale czy jak on my ty is and but what who how why where this that they are was do go w z'.split())
WHOLE = frozenset(('d-day',))

STRETCHED = re.compile(rf"(?<![\w'’-])(?P<letter>{LETTER})(?:{GAP}(?P=letter)(?![\w'’])){{1,}}", re.IGNORECASE)
LONG_LETTER = re.compile(rf'({LETTER})\1{{3,}}', re.IGNORECASE)
HYPHENATED = re.compile(rf"(?<![\w'’-])(?P<parts>(?:{LETTER}{{1,4}}(?:[-–—]|[ \t]*(?:\.{{2,}}|…)[ \t]*))+)(?P<word>{LETTER}[\w'’]*)", re.IGNORECASE)
TURN = re.compile(r'(?:\n|[.!?…][ \t]+)[–—-]')
WORD = re.compile(r"[\w'’]+(?:-[\w'’]+)*")


def spoken_times(count):
    if count < 3:
        return count
    return 1 if count == 3 else 2 if count < 6 else 3


def shorten_repetitions(text, *, translated=False):
    """Stutters become one word, stretched sounds one sound, long runs of the same words get shorter."""
    if translated:
        return _shorten_runs(LONG_LETTER.sub(_three_letters, text), lambda count: min(count, 3))
    text = LONG_LETTER.sub(_three_letters, text)
    text = HYPHENATED.sub(_join_stutter, text)
    text = STRETCHED.sub(_join_letters, text)
    return _shorten_runs(_join_fragments(text), spoken_times)


def _three_letters(match):
    return match[0][:3] if match[0][:3].isupper() and match[0].isupper() else match[0][0] + match[0][1].lower() * 2


def _match_case(first, word):
    return word[0].upper() + word[1:] if first[0].isupper() and word[0].islower() else word


def _join_stutter(match):
    parts, word = re.findall(LETTER + '+', match['parts']), match['word']
    low = word.casefold()
    start = len(parts)
    while start and low.startswith(parts[start - 1].casefold()) and (start == len(parts) or len(parts[start - 1]) <= len(parts[start])):
        start -= 1
    fragments = parts[start:]
    if not fragments:
        return match[0]
    if match[0].casefold() in WHOLE:
        return match[0]
    shorter = [part for part in fragments if len(part) < len(low)]
    dotted = '-' not in match['parts'] and '–' not in match['parts'] and '—' not in match['parts']
    if not shorter:
        if dotted or low != 'i' and (len(low) < 2 or low not in STUTTERED):
            return match[0]
    elif len(fragments) == 1 and (fragments[0].casefold() in PREFIXES or len(fragments[0]) > 3 or (dotted and (fragments[0].casefold() in ONE_LETTER_WORDS or len(fragments[0]) > 1 and any(char in VOWELS for char in fragments[0].casefold())))):
        return match[0]
    if start:
        position = [found.start() for found in re.finditer(LETTER + '+', match['parts'])][start]
        if match['parts'][position - 1] in '-–—':
            return match[0]
        return match['parts'][:position] + _match_case(fragments[0], word)
    return _match_case(fragments[0], word)


def _join_letters(match):
    letters = re.findall(LETTER, match[0])
    letter, count = letters[0], len(letters)
    low = letter.casefold()
    following = match.string[match.end():match.end() + 1]
    if low == 'i' and letters[-1] == 'I':
        return match[0] if count == 2 else 'I'
    if count == 2:
        return match[0] if '-' in match[0] or low in ONE_LETTER_WORDS or letter.isupper() and letters[1].isupper() else letter + low
    if '-' in match[0] and letter.isupper() and following not in ',.!?… ':
        return match[0]
    return letter + low * 2


def _join_fragments(text):
    """"Kurw kakurw kakurwa": pieces of one word growing into the whole word."""
    words = list(WORD.finditer(text))
    for index in range(len(words) - 2):
        first = words[index][0].casefold()
        if len(first) < 3 or not first.isalpha():
            continue
        last = index
        while last + 1 < len(words) and _grows(words[last][0].casefold(), words[last + 1][0].casefold(), first) \
                and not text[words[last].end():words[last + 1].start()].strip(' .…-'):
            last += 1
        final = words[last][0]
        if last - index < 2 or final.casefold() == first:
            continue
        final = final[final.casefold().index(first):]
        return text[:words[index].start()] + _match_case(words[index][0], final) + _join_fragments(text[words[last].end():])
    return text


def _grows(piece, longer, first):
    if not 0 <= len(longer) - len(piece) <= 2:
        return False
    return longer.startswith(piece) or any(longer[0] == first[0] and longer[size:].startswith(first) for size in (1, 2))


def _shorten_runs(text, allowed):
    for size in (1, 2, 3):
        text = _shorten_size(text, size, allowed)
    return text


def _shorten_size(text, size, allowed):
    words = list(WORD.finditer(text))
    keys = [word[0].casefold().replace('’', "'") for word in words]
    out, position, index = [], 0, 0
    while index + 2 * size <= len(words):
        unit = keys[index:index + size]
        count = 1
        while keys[index + count * size:index + (count + 1) * size] == unit and _joined(text, words, index + count * size, size):
            count += 1
        single = unit[0]
        if (count < 3 or any(any(char.isdigit() for char in key) for key in unit) or size > 1 and len(set(unit)) == 1
                or size == 1 and len(single) == 1 and single != 'i'):
            index += 1
            continue
        keep = min(count, 3) if size == 1 and single in SOUNDS else allowed(count)
        if keep < count:
            last_kept = words[index + keep * size - 1]
            out.append(text[position:last_kept.end()])
            position = words[index + count * size - 1].end()
        index += count * size
    out.append(text[position:])
    return ''.join(out)


def _joined(text, words, index, size):
    gaps = [text[words[k - 1].end():words[k].start()] for k in range(index, index + size)]
    return all(not gap.strip(' \t\n,.!?…–—-') and not TURN.search(gap) for gap in gaps)
