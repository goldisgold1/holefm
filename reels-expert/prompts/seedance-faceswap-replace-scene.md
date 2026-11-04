# Seedance — Faceswap, REPLACE scene ("Motion Control — same background as IMAGE")

**Lane:** Seedance (WaveSpeed API)
**Use when:** Transplanting a reel's motion into OUR world — e.g. a bedroom reel becomes a car reel. Motion from the reference, environment from our scene pic, identity from our model pic.
**Inputs:** `@image1` = scene/environment reference (new world) · `@image2` = identity reference pic · `@video1` = scraped reference reel (motion ONLY)

---

## PROMPT (verbatim)

@image1 is the new starting frame and the complete visual reference for the new scene. Use @image1 as the environment, background, lighting, composition, and visual world.

@image2 is the exact identity reference for the new subject. Replace the original person in @video1 with the person from @image2.

Use @video1 only as the motion reference.

Motion preservation:

* transfer the exact same body movements, gestures, choreography, timing, speed, rhythm, posture changes, and physical actions from @video1
* reproduce the exact same camera movement, camera angle, lens perspective, framing, zoom, stabilization, and composition
* preserve every shot, cut, transition, and timing exactly as the original video

Scene replacement:

* completely replace the original environment and background from @video1 with the environment from @image1
* recreate the video as if the original action happened inside the world of @image1
* preserve the perspective, depth, lighting direction, shadows, and atmosphere from @image1
* extend the environment naturally beyond the frame while maintaining visual continuity

Subject identity replacement:

* replace the entire subject identity with @image2, including face, facial structure, hairstyle, and physical characteristics
* make the person look like the exact same person from @image2 throughout the whole video

Facial identity preservation:

* use @image2 as the only facial identity reference
* fully replace the original person's face with the face from @image2
* preserve the exact facial structure, bone structure, face shape, eyes, nose, lips, jawline, and unique facial characteristics from @image2
* maintain the same person identity in every frame

Identity separation:

* do not blend the original face with the reference face
* remove all facial features from the original subject
* do not keep any resemblance, structure, or characteristics from the original person
* the final subject must look like the person from @image2, not a mixture of both people

Temporal consistency:

* keep the same identity across all shots and cuts
* maintain facial likeness during movement, rotation, expressions, and difficult angles
* prevent identity drift throughout the video

Important:

* do not use the background from @video1
* do not change the motion from @video1
* do not invent new actions
* do not modify the camera movement
* do not change the timing or choreography
* do not add cinematic effects

The final result should look like the person from @image2 performed the exact motion from @video1, but was filmed inside the environment and visual world of @image1 from the beginning.
