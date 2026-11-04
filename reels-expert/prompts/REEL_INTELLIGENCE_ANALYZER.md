# Reel Intelligence Analyzer

Use this prompt only after local inspection has produced scene-aware frames and a timestamped
transcript, or has explicitly recorded that the Reel contains no speech.

## Task

Watch the supplied frames in timestamp order and read every transcript segment. Fill the provided
`reel-intelligence.v1` draft without changing its source, frame, transcript, or evidence IDs.

Describe the source Reel itself. Keep proposed adaptations in `proposed_adaptation`; never mix our
creative idea into an observed source field.

## Evidence rules

- Every observed claim must cite one or more supplied `frame:*` or `transcript:*` IDs.
- Use `status: unknown` with an empty value when the evidence does not prove a field.
- H/S/T/A/Q/P describes the causal viewing experience:
  - Hook: what immediately opens attention.
  - Situation: starting state and context.
  - Trigger: what changes that starting state.
  - Central action: what the subject actually does.
  - Viewer question: the open loop created for the viewer.
  - Payoff: the shown or spoken outcome that resolves the loop.
- H/S/T/A/Q/P, `what_happens`, `format`, props, environments, and dialogue are observed facts.
- Mechanism, Context, Core Tension, open-loop structure, Cluster fit, Brand fit, and Adaptation value
  may be inferred, but must still cite evidence and use an honest confidence level.
- Cluster fit asks whether the source story belongs to the selected Context × Core Tension. Brand fit
  asks whether its characterization/world already fits the active Brand Core. Adaptation value asks
  whether the evidence-backed story structure remains useful after translation through the active
  ICP, Position and Brand Core. A source may have high Cluster fit, low Brand fit and high Adaptation
  value; do not discard it or pretend it already fits the character.
- Record reusable visual execution patterns as observed, slide/frame-linked structures. Do not label
  a visual pattern causal unless a controlled test established it.
- Do not infer buyer motive, audience demographics, sales, attachment, paid demand, or geography.
- Do not call a rewritten Hook a new Execution Concept.

## Output

Return one JSON object matching the supplied draft exactly. Add:

- `analyzer.provider`
- `analyzer.model`
- `analyzer.analysis_id`
- concise `uncertainties`

Do not add prose outside the JSON.
