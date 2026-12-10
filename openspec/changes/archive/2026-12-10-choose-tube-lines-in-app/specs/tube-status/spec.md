# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
