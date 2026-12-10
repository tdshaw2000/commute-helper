# train-departures Specification

## Purpose

Shows the next trains for the current commute direction, from Realtime Trains, with the facts needed
to catch one: times, delay, destination, platform and anything that has gone wrong.

## Requirements

### Requirement: Departures for the current direction
The system SHALL list trains departing the origin station of the current direction that subsequently
call at the destination station (AYS then MYB, or MYB then AYS), including trains via either route
and trains that continue beyond the destination.

#### Scenario: Morning departures
- **WHEN** the direction is AYS to MYB
- **THEN** the list contains trains departing Aylesbury that call at London Marylebone

#### Scenario: Train running beyond Aylesbury
- **WHEN** the direction is MYB to AYS and a train from Marylebone calls at Aylesbury and terminates at Aylesbury Vale Parkway
- **THEN** the train is listed with destination "Aylesbury Vale Parkway"

### Requirement: Up to six trains in the next two hours
The system SHALL show at most 6 trains, in order of departure, whose departure is within the next 2
hours. When there are none it SHALL say "No trains in the next 2 hours".

#### Scenario: Busy period
- **WHEN** 8 trains depart in the next 2 hours
- **THEN** the first 6 by departure time are shown

#### Scenario: Quiet period
- **WHEN** 4 trains depart in the next 2 hours
- **THEN** those 4 are shown

#### Scenario: No trains
- **WHEN** Realtime Trains reports no services in the window
- **THEN** the panel says "No trains in the next 2 hours"

### Requirement: Times are London local time
The system SHALL show times as 24-hour London local time (HH:MM). Service times that arrive without a
UTC offset SHALL be read as Europe/London local time.

#### Scenario: Summer time without offset
- **WHEN** Realtime Trains gives a scheduled departure of "2026-07-01T08:14:00" with no offset
- **THEN** the train is shown departing at 08:14

### Requirement: Scheduled time, expected time and delay
Each train SHALL show its scheduled (public timetable) departure time. When the expected time differs
from the scheduled time, it SHALL also show the expected time as its status ("Exp HH:MM") and the
delay in whole minutes on the line beneath. When the train has no live report yet, it SHALL say so
instead of "On time".

#### Scenario: On time
- **WHEN** the expected departure equals the scheduled departure
- **THEN** the train shows the scheduled time and "On time"

#### Scenario: Delayed
- **WHEN** a train is scheduled at 17:27 and expected at 17:35
- **THEN** it shows 17:27 and "Exp 17:35", with "+8 min" on the line beneath

#### Scenario: Departed
- **WHEN** an actual departure time is known
- **THEN** the actual time is used as the expected time

#### Scenario: No live report
- **WHEN** a train has no realtime report yet
- **THEN** it shows the scheduled time and "No report" instead of "On time"

### Requirement: Platform state is shown prominently
Each train SHALL show its platform as the most prominent item after the time, in one of three states:
confirmed (an actual platform is known), not yet confirmed (only a forecast or planned platform is
known), or unknown (no platform). A confirmed platform SHALL be shown inverted (black digits on an
amber block); a not-yet-confirmed platform SHALL be shown as a plain amber number; an unknown platform
SHALL be shown as "-". Assistive technology SHALL be told which state the platform is in.

#### Scenario: Confirmed platform
- **WHEN** the platform data is planned "5" and actual "5"
- **THEN** platform 5 is shown inverted, and a screen reader hears "Platform 5, confirmed"

#### Scenario: Not yet confirmed
- **WHEN** the platform data is planned "5" and forecast "5" with no actual
- **THEN** platform 5 is shown as a plain number, and a screen reader hears "Platform 5, not yet confirmed"

#### Scenario: Platform changed
- **WHEN** the platform data is planned "4" and actual "2"
- **THEN** platform 2 is shown inverted, with "Platform was 4" on the line beneath

#### Scenario: Unknown
- **WHEN** no platform is given
- **THEN** the platform shows as unknown ("-")

### Requirement: Cancelled trains are flagged
A cancelled train SHALL stay in the list, clearly marked "Cancelled", with the cancellation reason
when one is given.

#### Scenario: Cancelled with reason
- **WHEN** a train's departure is cancelled and a reason "Shortage of train crew" is given
- **THEN** it shows "Cancelled" and the reason

### Requirement: Altered trains are flagged
A train that now starts or terminates somewhere other than planned, or is diverted, SHALL be clearly
marked as altered and SHALL show where it now runs to. A train that no longer calls at the
destination station SHALL be marked as not calling there.

#### Scenario: Terminates short
- **WHEN** a train from Marylebone to Aylesbury now terminates at Amersham
- **THEN** it shows "Altered: terminates at Amersham" and is marked as not reaching Aylesbury

#### Scenario: Delay reason
- **WHEN** a train is delayed and a delay reason is given
- **THEN** the reason is available on that train

### Requirement: Bus replacement is flagged
A service operated by a replacement bus SHALL be marked "Bus" on that train's line beneath.

#### Scenario: Replacement bus
- **WHEN** the service mode is a replacement bus
- **THEN** the train shows "Bus" on its line beneath

### Requirement: Calling points on demand
The user SHALL be able to expand a train to see its calling points, with each stop's scheduled and
expected time. Calling points SHALL be fetched only when a train is expanded.

#### Scenario: Expand a train
- **WHEN** the user expands a train
- **THEN** its calling points are shown in order with scheduled and expected times

#### Scenario: Calling points unavailable
- **WHEN** calling points cannot be fetched
- **THEN** the expanded row says they are unavailable and the rest of the panel is unaffected

### Requirement: Degraded live data is flagged
When Realtime Trains reports that its live data is limited, absent or degraded, the train panel SHALL
show a warning that times may be timetable-only.

#### Scenario: Realtime data limited
- **WHEN** the system status reports realtime data as limited
- **THEN** the panel shows "Live data limited: times may be timetable only"
### Requirement: Station departure board look
The train list SHALL look like a UK station dot-matrix departure board: amber lettering on a black
board, in a dot-matrix font, in both light and dark mode. Each train SHALL take one main line with,
in this order, its scheduled time, destination, platform and status; any further facts about the
train SHALL go on a line beneath. All text on the board SHALL be amber (or black on amber for the
confirmed platform) and SHALL meet WCAG AA contrast. The board SHALL NOT fade, colour, glow, scroll or
animate any text.

#### Scenario: Board in light mode
- **WHEN** the device prefers a light colour scheme
- **THEN** the train board is black with amber lettering

#### Scenario: One line per train
- **WHEN** a train is on time with a known platform
- **THEN** its time, destination, platform and "On time" are on one line

#### Scenario: Cancelled train
- **WHEN** a train is cancelled
- **THEN** its time and destination are shown in the same amber as other trains, not faded, with "Cancelled" as its status

### Requirement: Short destination names
The board SHALL show destinations by an agreed short name where one exists, and by their full name
otherwise. The agreed short names are:

| Realtime Trains name | Shown as |
|---|---|
| London Marylebone | Marylebone |
| Aylesbury Vale Parkway | Aylesbury VP |
| Chalfont & Latimer | Chalfont |
| Harrow-on-the-Hill | Harrow on Hill |
| Princes Risborough | Princes Risboro |
| Seer Green & Jordans | Seer Green |
| Sudbury Hill Harrow | Sudbury Hill |
| Sudbury & Harrow Road | Sudbury & Hrw Rd |

A destination SHALL never be cut short with an ellipsis: a name that does not fit SHALL wrap onto
another line. Assistive technology SHALL be given the full name. Messages that name a station, such
as "Altered: terminates at …", SHALL keep the full name.

#### Scenario: Marylebone
- **WHEN** a train's destination is "London Marylebone"
- **THEN** the board shows "Marylebone"

#### Scenario: Aylesbury Vale Parkway
- **WHEN** a train's destination is "Aylesbury Vale Parkway"
- **THEN** the board shows "Aylesbury VP" and a screen reader hears "Aylesbury Vale Parkway"

#### Scenario: Name with no short form
- **WHEN** a train's destination is "High Wycombe"
- **THEN** the board shows "High Wycombe"

#### Scenario: Long unknown name on a narrow phone
- **WHEN** a destination has no short form and does not fit on a 320 pixel wide screen
- **THEN** it wraps onto another line, is shown in full, and nothing scrolls sideways

### Requirement: Board clock
The board's top line SHALL show the current direction and a clock. The clock SHALL always show the
real current London time (HH:MM:SS, 24-hour), whatever the device's time zone, updating every
second, independently of the train data, so it stays correct when the data is stale or the device
is offline. It SHALL show the correct time as soon as the page becomes visible again.

#### Scenario: Device in another time zone
- **WHEN** the device's time zone is New York and it is 08:09:41 in London
- **THEN** the clock shows 08:09:41

#### Scenario: Summer time
- **WHEN** it is 2026-07-01 07:09:41 UTC
- **THEN** the clock shows 08:09:41

#### Scenario: Stale data
- **WHEN** the train data is 5 minutes old
- **THEN** the clock still shows the current time and the panel is marked stale

#### Scenario: Back from the background
- **WHEN** the page has been hidden for 10 minutes and becomes visible
- **THEN** the clock shows the current time straight away
