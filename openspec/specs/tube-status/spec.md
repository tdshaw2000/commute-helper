# tube-status Specification

## Purpose

Shows the current status of the Tube lines the user cares about, from the TfL Unified API, in as
little space as possible on a good day and with the detail needed on a bad one.

## Requirements

### Requirement: Configurable lines
The system SHALL show a configured set of Tube lines. The default set SHALL be Hammersmith & City,
Circle, Metropolitan, Central and Jubilee. Configuration SHALL allow any Tube line to be shown or
hidden. Lines SHALL appear in a fixed order (the order configured).

#### Scenario: Default lines
- **WHEN** no line configuration is given
- **THEN** exactly Hammersmith & City, Circle, Metropolitan, Central and Jubilee are shown

#### Scenario: Adding a line
- **WHEN** the configuration adds Bakerloo
- **THEN** Bakerloo is shown as well

#### Scenario: Unknown line id
- **WHEN** the configuration names a line TfL does not return
- **THEN** the app starts, logs a warning naming the line, and shows the other lines

### Requirement: Good Service lines in one compact row
Lines whose only status is Good Service SHALL be shown together in a single compact row, each as its
line name in its TfL line colour with a tick.

#### Scenario: All good
- **WHEN** all five configured lines have Good Service
- **THEN** the Tube panel is one row of five coloured line names with ticks

### Requirement: Disrupted lines get their own row
Each line with any status other than Good Service SHALL get its own row showing the line name in its
TfL colour and every current status description, worst first. The reason text SHALL be hidden until
the user expands the row.

#### Scenario: One line disrupted
- **WHEN** Jubilee has "Severe Delays" and the other lines have Good Service
- **THEN** four lines appear in the compact row and Jubilee has its own row reading "Severe Delays"

#### Scenario: Several statuses on one line
- **WHEN** Metropolitan has both "Part Suspended" and "Severe Delays"
- **THEN** its row shows both, with "Part Suspended" first

#### Scenario: Expanding a reason
- **WHEN** the user expands a disrupted line's row
- **THEN** the full reason text from TfL is shown

### Requirement: TfL line colours
Each line SHALL be shown in its official TfL line colour, with text that stays readable against it.

#### Scenario: Readable label
- **WHEN** the Circle line (yellow) is shown
- **THEN** its name is drawn in a dark text colour that meets WCAG AA contrast against the yellow

### Requirement: TfL attribution
The Tube panel SHALL always show "Powered by TfL Open Data", linked to TfL's open data page.

#### Scenario: Attribution present
- **WHEN** the Tube panel is shown, in any state including errors
- **THEN** "Powered by TfL Open Data" is visible and is a link to TfL
