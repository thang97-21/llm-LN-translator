# japanese_readings.json

Readings used by `src/Deepseek/common/ateji.py` to tell a pronunciation from ruby
that is a second word.

- `kanji`: every reading of each character, from KANJIDIC2 (on, kun, and name readings)
- `words`: whole words whose reading their characters do not explain (今日 is きょう),
  from JMdict

Readings are stored folded: small kana written large, voicing removed, long vowels
levelled. Built from the KANJIDIC2 and JMdict tables in the `jamdict-data` 1.5
package.

KANJIDIC2 and JMdict are the property of the Electronic Dictionary Research and
Development Group (https://www.edrdg.org) and are used under its licence,
Creative Commons Attribution-ShareAlike 4.0. This file is a derivative and carries the
same licence.
