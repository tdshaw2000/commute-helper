# Spec Delta

## MODIFIED Requirements

### Requirement: Platform state is shown prominently
Each train SHALL show its platform as the most prominent item after the time, in one of three states:
confirmed (an actual platform is known), not yet confirmed (only a forecast or planned platform is
known), or unknown (no platform). A confirmed platform SHALL be shown inverted, drawn in dots: a
block of lit amber dots with the platform number left as unlit dots, using the board font's bold
letter shapes, dots the same size and spacing as the board's lettering, and a lit border two dots
wide. A not-yet-confirmed platform SHALL be shown as a plain amber number; an unknown platform SHALL
be shown as "-". A confirmed platform that cannot be drawn in dots (it has a character the board
font's dot table lacks, or the block would be wider than the platform column) SHALL be shown as a
solid amber block with black characters. Showing the platform SHALL NOT make a train row taller.
Assistive technology SHALL be told which state the platform is in.

#### Scenario: Confirmed platform
- **WHEN** the platform data is planned "5" and actual "5"
- **THEN** platform 5 is shown as a block of lit dots with the 5 unlit, and a screen reader hears "Platform 5, confirmed"

#### Scenario: Dot block size
- **WHEN** a confirmed one-digit platform is shown
- **THEN** its block is 11 dots tall and the digit's width plus 4 dots wide, on the same dot spacing as the lettering, and the row is no taller than a row with an unconfirmed platform

#### Scenario: Two-digit platform
- **WHEN** the confirmed platform is "12"
- **THEN** it is drawn as a dot block with both digits unlit, inside the platform column

#### Scenario: Platform that cannot be drawn in dots
- **WHEN** the confirmed platform contains a character with no dot pattern, or is too wide for the platform column
- **THEN** it is shown as a solid amber block with black characters, and a screen reader still hears it as confirmed

#### Scenario: Not yet confirmed
- **WHEN** the platform data is planned "5" and forecast "5" with no actual
- **THEN** platform 5 is shown as a plain number, and a screen reader hears "Platform 5, not yet confirmed"

#### Scenario: Platform changed
- **WHEN** the platform data is planned "4" and actual "2"
- **THEN** platform 2 is shown as a dot block with the 2 unlit, with "Platform was 4" on the line beneath

#### Scenario: Unknown
- **WHEN** no platform is given
- **THEN** the platform shows as unknown ("-")
