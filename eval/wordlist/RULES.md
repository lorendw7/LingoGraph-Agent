# Rules for judging "beginner" words (Stage 1a)

Each sampled word gets exactly one label. The rules were fixed before judging.

## Not a usable learning word

| Label | Meaning | Examples |
| --- | --- | --- |
| `letter` | A single letter or a fragment | `T`, `l`, `h` |
| `name` | A person, place, team or brand name | `Hudson`, `Milan`, `Canada` |
| `abbreviation` | An abbreviation, acronym or word written in capitals | `ARC`, `CAMP` |
| `capitalized` | A common word stored with a capital letter, so it reads as a name (`Rock`, `Clay`) | `Rock`, `Chill` |
| `foreign` | A word from another language | `der` |
| `archaic` | An old or poetic form | `o'er` |
| `offensive` | A swear word or vulgar word | `shit` |

## Usable, but not a beginner word

| Label | Meaning |
| --- | --- |
| `too_hard` | A real, correctly written word that a beginner course (CEFR A1–B1) would not normally teach, for example `hence`, `eligible`, `intensity` |

## Beginner word

| Label | Meaning |
| --- | --- |
| `ok` | A real word a beginner course (A1–B1) would teach. Inflected forms (`talking`) count as `ok` |

## Metrics

- **Unusable rate** = words with a label from the first table / 50. This is the main metric: these words
  should never reach a learner.
- **Too-hard rate** = `too_hard` / 50. This is softer, because the CEFR level is a judgement.
- **Beginner rate** = `ok` / 50.

## Limits

- The judge is one reviewer (Claude), working from general knowledge of English and CEFR levels, not
  from a CEFR word list lookup. Borderline levels (B1 vs B2) are a judgement call.
- 50 words per sample is small: a rate of 38% has a 95% interval of roughly ±13 points.
