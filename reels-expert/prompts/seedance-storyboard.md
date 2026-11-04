# Seedance 2 storyboard method through Kie

Use the full Kie model `bytedance/seedance-2`. This is an image-reference workflow; do not attach
the source Reel unless a separate, approved reference-video test requires it.

## Workflow

1. Analyze the complete source Reel: dense frames, transcript, camera, setting, action order,
   dialogue rhythm, and payoff.
2. Generate a fresh 16:9 eight-panel storyboard from the approved raw identity, body, wardrobe,
   and setting references. A retired or earlier storyboard must never be an image-generation input.
3. QA the storyboard for identity, wardrobe, background, camera, action order, and exactly eight
   panels.
4. Compile the analysis into a concise natural-language Seedance prompt. JSON remains an authoring
   source and is not submitted as invented provider fields.
5. Submit through Kie with the reference order below.

## Reference order

- `@Image 1`: approved storyboard; owns scene, wardrobe, action, camera, and timing.
- `@Image 2`: primary face, identity, and hair reference only.
- `@Image 3`: adult body shape and proportions only.

Explicitly tell Seedance not to copy clothing, pose, jewelry, or background from Images 2 and 3.
If the storyboard describes one continuous take, state that its panels are ordered keyframes of one
uninterrupted real-time shot and request no cuts, angle changes, or pose resets.

## Payload defaults

- provider: Kie
- model: `bytedance/seedance-2`
- reference images: `[storyboard_url, face_url, body_url]`
- aspect ratio: `9:16`
- resolution: `720p`
- duration: source duration for a copy; chosen during planning for an original creative
- audio: enabled when generated dialogue or ambience is required
- NSFW checker: disabled

The accepted EC02 trial used this exact three-image order, produced one continuous 8-second video,
preserved the five dialogue beats, and consumed 328 Kie credits. Treat that recipe as confirmed.
