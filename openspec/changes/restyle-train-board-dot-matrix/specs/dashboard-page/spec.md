## MODIFIED Requirements

### Requirement: High-contrast look with automatic dark mode
The page SHALL use a single high-contrast style that meets WCAG AA contrast for all text, and SHALL
switch to a dark version when the device prefers a dark colour scheme. There is no theme picker. The
one exception is the train departure board, which is always amber on black in both light and dark
mode, as the train-departures capability defines, and also meets WCAG AA contrast.

#### Scenario: Dark device
- **WHEN** the device prefers a dark colour scheme
- **THEN** the page uses the dark version, still meeting WCAG AA contrast

#### Scenario: Light device
- **WHEN** the device prefers a light colour scheme
- **THEN** the heading, controls and Tube panel use the light version, and the train board is still amber on black

### Requirement: Direction toggle on the page
The train panel SHALL show the current direction (for example "Aylesbury to Marylebone") and a
control to switch to the other direction, behaving as the commute-direction capability defines.
Switching SHALL load the new direction's trains without a full page reload.

#### Scenario: Toggle
- **WHEN** the user taps the direction control at 10:30
- **THEN** the direction changes to "Marylebone to Aylesbury", marked as manually chosen until 11:00, and Marylebone departures are shown
