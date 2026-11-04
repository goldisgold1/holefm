# Creative Scene Compiler for Seedance and WAN

Use this module for original concepts and storyboard-driven Seedance 2.0 or WAN 3.0 scenes: skits,
two-person interactions, complicated solo actions and complicated talking heads. It converts a
Strategy Cluster and execution concept into a concise, provider-ready scene plan.

Do not apply it to the operator's exact Easymode Copy prompt, a direct identity/outfit replacement,
SCAIL dancing, or the default no-prompt Kling Motion Control workflow. In a driver-based copy, the
source video already owns motion, timing and camera behavior.

## Required inputs

- Strategy Cluster and the audience-facing payoff it is meant to repeat.
- Execution concept: the new situation, hook and ending.
- Selected Character Core version and identity assets.
- Generator and provider: Seedance 2.0 through Kie or standard WAN 3.0 through Kie unless overridden.
- Duration, aspect ratio and resolution from the current model preset.
- Attachment-role map: identity, body, outfit, setting, first frame, storyboard, motion and audio.
- Dialogue/audio intent and whether the concept is original or source-derived.

If a source Reel is present, use Gemini's structured analysis as observation. Keep observed source
behavior separate from creative changes. An original concept starts directly with GPT/Codex.

## Authoring schema

This JSON is an authoring format. Its keys are not API fields. Serialize the completed scene plan into
the endpoint's supported prompt string unless the selected provider explicitly accepts structured
JSON.

```json
{
  "strategy_cluster": "",
  "execution_concept": "",
  "premise": "",
  "payoff": "",
  "character_core_version": "",
  "assets": [
    {"label": "Image 1", "role": "identity", "controls": "face, hair, skin, body"}
  ],
  "first_frame": {
    "framing": "",
    "positions": "",
    "setting": "",
    "locked_details": []
  },
  "shots": [
    {
      "time": "0.0-0.0s",
      "composition": "",
      "action": "",
      "acting": "",
      "camera": "",
      "dialogue_or_audio": ""
    }
  ],
  "continuity_locks": [],
  "negative_prompt": "",
  "output": {
    "model": "",
    "duration_seconds": 0,
    "aspect_ratio": "9:16",
    "resolution": "720p",
    "audio_plan": ""
  }
}
```

## Compile the scene

### 1. Lock the creative purpose

Write one premise and one payoff. The execution may change, but it must still deliver the selected
Strategy Cluster's recurring experience and remain consistent with the Character Core.

### 2. Assign every reference

Name references in upload order inside each media type: `Image 1`, `Image 2`, `Video 1`, and so on.
State what each reference controls. Do not let one reference silently override another.

### 3. Declare the opening image and geometry

Describe the first visible frame, subject placement, depth and important objects. Use ordinary spatial
language such as left, center, right, foreground and background. Include only details visible at the
chosen framing.

### 4. Write timed beats

- Give every beat a time range.
- Use one main action and one main camera behavior per beat.
- Give every visible person an observable action or reaction.
- Preserve action order, contact and object continuity across cuts.
- Describe acting through visible behavior: gaze, mouth, brows, shoulders, hands, pauses and weight
  shifts. Avoid internal emotions that cannot be rendered.

### 5. Own dialogue and audio

- Start from the approved EC's `dialogue_plan`. Its `script` is the production dialogue. Its
  `cadence_notes` and transcript-linked market sources define sentence length, vocabulary,
  conversational looseness and escalation rhythm. Preserve those market language traits while
  writing fresh lines for the new situation; do not replace them with polished generic copy.
- Every spoken EC must cite at least one analyzed market Reel dialogue ingredient through real
  `transcript:*` evidence. If that evidence or the final script is missing, stop with
  `MISSING_EVIDENCE` rather than improvising dialogue.
- Identify the speaker consistently and put exact spoken lines in quotation marks.
- Specify what listeners do so they do not mouth the speaker's words.
- For source-derived work, never invent dialogue, music or sound effects that are absent from the
  approved adaptation.
- For an original concept, write only the dialogue and sound needed for its hook and payoff.
- Apply the current model preset's final-audio rule after generation.

### 6. Finish with continuity locks

Lock only properties that matter across the whole clip: character identity, body proportions, outfit,
location, prop ownership, screen direction, lighting logic and audio ownership. Put model-specific
negative prompts in their supported field; do not invent a universal negative prompt where none has
been tested.

## Provider compilation

### Seedance 2.0 storyboard copy

Use the structured analysis as the authoring source, then compile it into the confirmed natural-language
`@Image 1` / `@Image 2` / `@Image 3` prompt. The provider receives the approved storyboard first,
the face/identity reference second, and the body-proportions reference third. Do not submit raw JSON
as invented provider fields. Follow [seedance-storyboard.md](seedance-storyboard.md).

### Seedance 2.0 original creative

Build the schema from the Strategy Cluster and execution concept, generate the storyboard with the
selected image tool, then send the storyboard, required identity assets and compiled prompt through
the selected Kie workflow. No Gemini step is required without a source video.

### WAN 3.0 creative

Use standard WAN 3.0 through Kie (`wan/3-0-video`). Choose the render contract before compiling:

- Continuous take: begin with `Generate single shot.` and use face, body, and one clean opening frame,
  or an approved reference video. Do not send an eight-panel storyboard grid. Describe connected
  motion in prose and explicitly request one uninterrupted take, fixed camera behavior, and no cuts.
- Genuine multi-shot scene: begin with `Generate multi-shot video.`, attach face, body, and the approved
  storyboard, then use numbered shots with time ranges.

Preserve the exact reference labels used in upload order. Treat JSON as the authoring source when Kie
expects a prompt string; never turn authoring keys into invented API fields.

## Quality gate

- The scene has one clear hook, escalation and payoff appropriate to its duration.
- Every attachment has one declared role.
- The selected identity remains the same person in every shot.
- Every visible subject has an action or reaction in each relevant beat.
- Dialogue ownership, pauses and listener behavior are unambiguous.
- Camera instructions support the action and do not contradict the storyboard or first frame.
- The prompt uses the existing amateur smartphone/UGC realism rules and avoids generic cinematic
  quality language that causes glossy output.
- Final provider prose stays compact and removes repeated descriptions. Follow the current guide's
  shot-level limits rather than importing a fixed long-form prompt target.
- Duration, aspect ratio, resolution, audio and supported reference combinations are checked against
  the selected live endpoint before a paid submission.

## Save the result as a reusable recipe

Store the exact compiled prompt or JSON, attachments and their roles, settings, output, result verdict,
observed failures and the single variable chosen for the next test. Mark the recipe `confirmed`,
`experiment`, or `rejected` so later jobs do not confuse an idea with a successful model-specific rule.
