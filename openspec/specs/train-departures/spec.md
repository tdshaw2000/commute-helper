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
from the scheduled time, it SHALL also show the expected time and the delay in whole minutes. When
the train has no live report yet, it SHALL say so instead of "On time".

#### Scenario: On time
- **WHEN** the expected departure equals the scheduled departure
- **THEN** the train shows the scheduled time and "On time"

#### Scenario: Delayed
- **WHEN** a train is scheduled at 17:27 and expected at 17:35
- **THEN** it shows 17:27, expected 17:35, and "+8 min"

#### Scenario: Departed
- **WHEN** an actual departure time is known
- **THEN** the actual time is used as the expected time

#### Scenario: No live report
- **WHEN** a train has no realtime report yet
- **THEN** it shows the scheduled time and "No report" instead of "On time"

### Requirement: Platform state is shown prominently
Each train SHALL show its platform as the most prominent item after the time, in one of three states:
confirmed (an actual platform is known), not yet confirmed (only a forecast or planned platform is
known), or unknown (no platform). Confirmed and not-yet-confirmed platforms SHALL look different.

#### Scenario: Confirmed platform
- **WHEN** the platform data is planned "5" and actual "5"
- **THEN** platform 5 is shown as confirmed

#### Scenario: Not yet confirmed
- **WHEN** the platform data is planned "5" and forecast "5" with no actual
- **THEN** platform 5 is shown as not yet confirmed

#### Scenario: Platform changed
- **WHEN** the platform data is planned "4" and actual "2"
- **THEN** platform 2 is shown as confirmed, with an indication that it changed from 4

#### Scenario: Unknown
- **WHEN** no platform is given
- **THEN** the platform shows as unknown ("–")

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
A service operated by a replacement bus SHALL be marked "Bus".

#### Scenario: Replacement bus
- **WHEN** the service mode is a replacement bus
- **THEN** it shows "Bus" next to the time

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
