# Floor Flipping

## Core Principle

The user does not become their dream. They become their standards.

A floor is the lowest behavior/output the user tolerates.

## Product Rules

- Track current floor, current ceiling, average state, desired floor.
- Use 14-day rolling data by default.
- Current floor = 25th percentile of recent behavior.
- Average state = mean.
- Ceiling = 90th percentile.
- Floor flips only after 7 consecutive days or 12/14 days at/above desired floor.
- Show “You are maintaining, not transcending” after 2 floor-only days.

## UI

Show:
- Current Floor
- Average State
- Ceiling
- Next Floor
- Active Floor Upgrade Mission
