# The script file

A video is one `script.json`. The complete example is
[examples/paper-folding/script.json](../examples/paper-folding/script.json).

```json
{
  "title": "My first video",
  "language": "en",
  "badge": "SCIENCE",
  "voice": { "provider": "piper" },
  "scenes": [
    { "type": "title", "headline": "Why is the sky blue?", "sentences": ["Look up on a clear day."] }
  ]
}
```

| Field | Meaning |
|---|---|
| `language` | Two-letter code. `en` and `de` have a default Piper voice and full support in the listening check. |
| `badge` | Small line at the top of every scene (optional) |
| `voice` | `provider` plus settings of that provider, see below |
| `theme` | Colors as `#RRGGBB`: `background`, `panel`, `accent`, `text`, `warning` (optional) |
| `scenes` | The scenes in order |

## Scenes

Every scene has a `type` and `sentences`, the text that is spoken. Optional everywhere: `id` (lower-case
letters, digits, hyphens) and `pause_after` in seconds.

| Type | Required | Optional | What you see |
|---|---|---|---|
| `title` | `headline` | `kicker`, `stamp` | Large headline, a stamp lands on its word |
| `question` | `options` (2 to 4) | `hint` | The question word by word, then the answers and a pause of 2.6 s to guess |
| `number` | `value` | `kicker`, `prefix`, `suffix`, `label` | A counter runs up to the value |
| `compare` | `left`, `right` | `top` | Two columns, each with `title`, `big` and `note` |
| `term` | `term` | `kicker` | The term, then the last sentence as its definition |
| `myth` | exactly 2 sentences | `kicker`, `stamp` | The first sentence is stamped as wrong, the second replaces it |
| `quote` | | `label`, `footer` | The sentences light up word by word |

`stamp`, `big` and `term` appear when the voice says their first word, `value` when it says the same number (or
else the first number in the scene). If nothing matches, they appear at a sensible moment in the scene.

Scenes that already show the sentence in large letters get no captions.

## Pronunciation, emphasis, pauses

| You write | Captions show | The voice says |
|---|---|---|
| `45\|forty_five` | 45 | forty five |
| `*not*` | not | *not*, with emphasis (ElevenLabs, Inworld; Azure standard voices with `"emphasis": true`) |
| `First this / then that.` | First this then that. | with a short pause |

Piper has no pause tag. There, `/` becomes a comma, or nothing after a punctuation mark.

For a word that a voice always gets wrong, add it to `voice`: `"lexicon": { "Barcelona": "Barsselona" }`.

## Voices

| `provider` | Key in `.env` | Useful settings |
|---|---|---|
| `piper` | none | `voice_id` (`en_US-ljspeech-medium`, `de_DE-thorsten-medium`, others only after a download by hand, see below), `speed` |
| `elevenlabs` | `ELEVENLABS_API_KEY` | `voice_id`, `model`, `speed`, `stability`, `similarity_boost`, `seed` |
| `inworld` | `INWORLD_API_KEY` | `voice_id`, `model`, `speed`, `delivery`, `instruction` |
| `cartesia` | `CARTESIA_API_KEY` | `voice_id`, `model`, `speed` |
| `azure` | `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` | `voice_id`, `region`, `parameters` |
| `silent` | none | `characters_per_second`. No sound, for working on the layout |

ElevenLabs, Inworld, Cartesia and Azure also know `pause_ms`; the defaults are at the top of each file in
`deeptok/providers/`. After a change to `voice`, run `voice` again.

Piper downloads only `en_US-ljspeech-medium` and `de_DE-thorsten-medium`, because Deeptok knows their checksums. For
another [Piper voice](https://huggingface.co/rhasspy/piper-voices), download its `.onnx` and `.onnx.json` file yourself into `.cache/deeptok/piper` in your home folder.

Paid services have no default voice. List them and copy an id:

```bash
python -m deeptok voices elevenlabs --language en
```
