# Master-face phenotype cues (synthetic realism — anti-uncanny-valley)

For GENERATING or EVALUATING a master face (a new model identity). Does NOT apply to the faceswap
prompt (`faceswap-refpic.md` is verbatim — never modify it). Scarlett's face is locked; use this when
building the NEXT identity or when QC-ing whether a generated ref reads as "real" to a viewer.

**Rule: subtle psychological cues over exaggerated perfection.** A perfectly symmetrical, filtered,
"plastic" face trips the uncanny valley → the viewer's subconscious flags it synthetic → confidence
in the persona collapses. Realism cues to REQUIRE in generation prompts / check in QC:

1. **Natural skin texture** — visible pores, slight blemishes, natural undertones, no heavy makeup
   base; should read like real photography on a professional lens (DSLR quality), not a render.
2. **Expressive, slightly asymmetrical gaze** — almond-shaped eyes with soft reflections; a "sleepy" /
   innocent look invites approachability rather than intimidation.
3. **Intentional asymmetry** — perfect symmetry is subconsciously detected as synthetic. Introduce
   minor deviations: slight jawline asymmetry, a marginally uneven smile, uniquely placed freckles.
4. **Consistency above all** — whatever face is chosen is rigidly maintained across ALL content
   (that's what the element/identity-QC pipeline enforces).

QC question to ask (Gemini/Codex vision): "Would a viewer scrolling past this believe it's a real
photo of a real woman? What single detail most reads as artificial?"
