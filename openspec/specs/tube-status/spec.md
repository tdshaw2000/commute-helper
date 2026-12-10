# tube-status Specification

## Purpose

Shows the current status of the Tube lines the user cares about, from the TfL Unified API, in as
little space as possible on a good day and with the detail needed on a bad one.

## Requirements

### Requirement: Configurable lines
The system SHALL show the Tube lines the user has chosen on the current device. A device with no
saved choice SHALL show the server's default set, which is Hammersmith & City, Circle, Metropolitan,
Central and Jubilee unless the server configuration names another set. Any Tube line can be chosen.
Lines SHALL always appear in one fixed order: Hammersmith & City, Circle, Metropolitan, Central,
Jubilee, then Bakerloo, District, Northern, Piccadilly, Victoria, Waterloo & City.

#### Scenario: Default lines
- **WHEN** neither the device nor the server configuration has chosen lines
- **THEN** exactly Hammersmith & City, Circle, Metropolitan, Central and Jubilee are shown

#### Scenario: Server default
- **WHEN** the server configuration names Central and Bakerloo and the device has no saved choice
- **THEN** exactly Central and Bakerloo are shown

#### Scenario: Adding a line
- **WHEN** the user adds District on this device
- **THEN** District is shown as well, after Jubilee

#### Scenario: Fixed order
- **WHEN** the user has chosen Victoria, Bakerloo and Circle
- **THEN** they are shown in the order Circle, Bakerloo, Victoria

#### Scenario: Choice is per device
- **WHEN** the user has added District on their phone
- **THEN** their phone still shows District after a reload, and another device still shows its own choice

#### Scenario: Unknown line id
- **WHEN** the configuration or a saved choice names a line TfL does not return
- **THEN** the app keeps working, the server logs a warning for an unknown configured line, and the other lines are shown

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

### Requirement: Line picker in the Tube panel
The Tube panel heading SHALL have a "Lines" button that opens, within the panel, a checklist of every
Tube line, each shown as its name in its line colour. While the list is open the button SHALL read
"Done" and close it. Ticking or unticking a line SHALL change the shown lines straight away and save
the choice on this device. The list SHALL offer "Reset to defaults" and say the choice is saved on
this device.

#### Scenario: Opening the picker
- **WHEN** the user taps "Lines"
- **THEN** a checklist of all 11 Tube lines appears in the Tube panel, the current lines ticked, and the button reads "Done"

#### Scenario: Ticking a line
- **WHEN** the picker is open and the user ticks Northern
- **THEN** Northern's status appears in the Tube panel without a page reload

#### Scenario: Closing the picker
- **WHEN** the user taps "Done"
- **THEN** the checklist closes and the chosen lines stay as set

#### Scenario: Reset
- **WHEN** the user taps "Reset to defaults"
- **THEN** the saved choice is removed and the server's default set is shown and ticked

#### Scenario: Compact when closed
- **WHEN** the picker is closed
- **THEN** the Tube panel is no taller than it would be without the Lines button

#### Scenario: Touch and keyboard
- **WHEN** the user reaches the Lines button and a line's checkbox by keyboard or touch
- **THEN** each is at least 44×44 CSS pixels, operable, and reports its open or ticked state to assistive technology

### Requirement: No lines chosen
When the user has unticked every line, the Tube panel SHALL say "No lines chosen" in place of line
statuses, and SHALL still show the Lines button and the TfL attribution.

#### Scenario: Everything unticked
- **WHEN** the user unticks all lines and taps "Done"
- **THEN** the Tube panel reads "No lines chosen", with the Lines button and "Powered by TfL Open Data" still shown
