# commute-direction Specification

## Purpose

Decides which way the commute runs at any moment: Aylesbury to London Marylebone in the morning,
the reverse from 11:00 London time, with a manual override for the exceptions.

## Requirements

### Requirement: Direction follows London time
The system SHALL choose the outbound direction, Aylesbury (AYS) to London Marylebone (MYB), when the
current time in Europe/London is from 00:00:00 up to and including 10:59:59, and the return direction,
MYB to AYS, from 11:00:00 to 23:59:59. This applies on every day of the week, including weekends and
bank holidays.

#### Scenario: Morning in winter (GMT)
- **WHEN** the time is 2026-12-09T10:59:59Z (10:59:59 GMT)
- **THEN** the direction is AYS to MYB

#### Scenario: Switch in winter (GMT)
- **WHEN** the time is 2026-12-09T11:00:00Z (11:00:00 GMT)
- **THEN** the direction is MYB to AYS

#### Scenario: Switch in summer (BST)
- **WHEN** the time is 2026-07-01T09:59:59Z (10:59:59 BST)
- **THEN** the direction is AYS to MYB
- **AND WHEN** the time is 2026-07-01T10:00:00Z (11:00:00 BST)
- **THEN** the direction is MYB to AYS

#### Scenario: Day the clocks go forward
- **WHEN** the time is 2026-03-29T09:59:59Z (10:59:59 BST, the day BST starts)
- **THEN** the direction is AYS to MYB
- **AND WHEN** the time is 2026-03-29T10:00:00Z
- **THEN** the direction is MYB to AYS

#### Scenario: Day the clocks go back
- **WHEN** the time is 2026-10-25T10:59:59Z (10:59:59 GMT, the day BST ends)
- **THEN** the direction is AYS to MYB
- **AND WHEN** the time is 2026-10-25T11:00:00Z
- **THEN** the direction is MYB to AYS

#### Scenario: After midnight
- **WHEN** the time is 00:30 London time
- **THEN** the direction is AYS to MYB

#### Scenario: Weekend
- **WHEN** the time is 09:00 London time on a Saturday
- **THEN** the direction is AYS to MYB

### Requirement: Manual override until the next automatic change
The user SHALL be able to switch to the other direction. The override SHALL last until the next
automatic change point (the next 11:00:00 or 00:00:00 London time, whichever comes first), after which
the time-based direction applies again.

#### Scenario: Override in the morning
- **WHEN** the user switches to MYB to AYS at 10:30 London time
- **THEN** the direction is MYB to AYS until 11:00:00
- **AND THEN** from 11:00:00 the direction is MYB to AYS because the time-based rule now gives it, and the override has ended

#### Scenario: Override in the evening
- **WHEN** the user switches to AYS to MYB at 18:00 London time
- **THEN** the direction is AYS to MYB until 00:00:00, after which the time-based rule applies

#### Scenario: Switching back
- **WHEN** an override is active and the user switches direction again
- **THEN** the override ends and the time-based direction applies

### Requirement: Override is per device
An override SHALL apply only to the browser on which it was made and SHALL survive a page reload on
that browser until it expires.

#### Scenario: Another device
- **WHEN** the user overrides the direction on their phone
- **THEN** a page open on another device still shows the time-based direction

#### Scenario: Reload keeps the override
- **WHEN** the user overrides the direction and reloads the page before the next change point
- **THEN** the overridden direction is still shown

### Requirement: Direction is visible
The page SHALL show which direction is in use and whether it comes from the time of day or from a
manual override.

#### Scenario: Override indicated
- **WHEN** an override is active
- **THEN** the page labels the direction as manually chosen and shows when it will switch back
