"""Tells the language of subtitles from their most common words."""
import unicodedata
from difflib import SequenceMatcher

COMMON_WORDS = {
    'pl': """ale aby bardzo bedzie bez byc bym byl byla bylo byly ci cie co cos czy czego dla do dlaczego dobra dobrze gdy gdzie go ich im
        jak jakis jego jej jest jestem jestes jesli juz kiedy kto ktory ktora ktore mam mamy masz mi mnie moj moja moze mozesz musi musimy musisz my
        na nam nas nasz nic nie niech nigdy nim niz od on ona oni pan pani po pod prosze przed przez przy sa sie skad sobie stad ta tak tam te tego tej ten teraz
        tez to tu tutaj twoj twoja ty tylko tym w was wiem wiesz wszystko wszyscy wy wiec z za ze zeby""",
    'en': """about all am an and any are at be been but by can come could did didn do does doesn don for from get go going good got had has have he her here him his how
        if into is isn it its just know let ll look me my not now of off okay on one our out over re right see she should so some take than that the them then there these
        they think this time to up us ve want was we were what when where who why will with won would yeah yes you your""",
    'es': """ahora al algo alguien aqui asi bien como con cuando de del donde el ella ellos en era eres es esa ese eso esta estaba estan estas este esto estoy
        gracias ha hace hacer hasta hay la las le les lo los mas mi muy nada nadie necesito nosotros nunca para pero por porque puede puedo que quien quiero se
        ser si sin sobre solo soy su tambien te tengo tiene tienes todo todos tu un una usted vamos ver y ya yo""",
}
COMMON_WORDS = {language: frozenset(words.split()) for language, words in COMMON_WORDS.items()}
SHARED = frozenset(word for words in COMMON_WORDS.values() for word in words if sum(word in other for other in COMMON_WORDS.values()) > 1)
LETTERS = {'pl': frozenset('ąćęłńśźż'), 'es': frozenset('ñ¿¡')}
SWITCH_SCORE = 3.0
MAX_SCORE = 5.0
FADING = 0.8


def words_of(text):
    plain = unicodedata.normalize('NFD', text.casefold().replace('ł', 'l'))
    plain = ''.join(c for c in plain if not unicodedata.combining(c))
    return ''.join(c if c.isalpha() else ' ' for c in plain).split()


def language_scores(text):
    words = [word for word in words_of(text) if word not in SHARED]
    scores = {language: float(sum(word in common for word in words)) for language, common in COMMON_WORDS.items()}
    for language, letters in LETTERS.items():
        scores[language] += min(2, sum(c in letters for c in text.casefold()))
    return scores


class LanguageWatch:
    def __init__(self, current, available):
        self.current = current
        self.available = available
        self._scores = dict.fromkeys(COMMON_WORDS, 0.0)
        self._last = ''

    def heard(self, text):
        """The language to switch to, or '' to stay."""
        text = ' '.join(text.split())
        if len(text) < 4 or SequenceMatcher(None, text, self._last, autojunk=False).ratio() > 0.6:
            return ''
        self._last = text
        found = language_scores(text)
        if not any(found.values()):
            return ''
        for language, score in found.items():
            self._scores[language] = min(MAX_SCORE, self._scores[language] * FADING + score)
        best = max(self._scores, key=self._scores.get)
        if best == self.current or best not in self.available:
            return ''
        others = max(score for language, score in self._scores.items() if language != best)
        if self._scores[best] < SWITCH_SCORE or self._scores[best] < 2 * others:
            return ''
        self.current = best
        return best


ORDERS = frozenset('run help wait hey hold move hurry follow watch listen please thanks man guys something anything nothing everything someone everyone never again'.split())


class PolishWatch:
    """Finds subtitles that are already Polish while a translation is switched on."""
    def __init__(self):
        self.polish = False

    def expects(self, text):
        scores = language_scores(text)
        words = words_of(text)
        polish = scores.pop('pl')
        scores['en'] += sum(word in ORDERS for word in words) + (words[-2:] == ['i', 'do'])
        other = max(scores.values())
        if polish > other and (any(c in LETTERS['pl'] for c in text.casefold()) or polish + words.count('to') >= 2):
            return True
        return self.polish and other <= polish

    def heard(self, text):
        self.polish = self.expects(text)
        return self.polish
