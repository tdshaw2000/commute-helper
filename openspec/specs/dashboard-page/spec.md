# dashboard-page Specification

## Purpose

The single page the user opens on their phone: trains and Tube status together, compact and easy to
read at a glance, always honest about how fresh the data is.

## Requirements

### Requirement: One compact page
The system SHALL serve one page showing the train panel above the Tube panel. On a 390×844 phone
screen, with 6 trains and all Tube lines in Good Service, everything except expanded details SHALL fit
without scrolling. Readability SHALL take priority over decoration.

#### Scenario: Typical phone
- **WHEN** the page is opened on a 390×844 viewport with 6 trains and no Tube disruption
- **THEN** both panels are fully visible without scrolling

#### Scenario: Narrow screen
- **WHEN** the viewport is 320 pixels wide
- **THEN** no content is cut off and nothing scrolls sideways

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

### Requirement: Automatic refresh
The page SHALL refresh train data about every 30 seconds and Tube data about every 60 seconds without
a full page reload, and SHALL refresh both straight away when the page becomes visible again after
being hidden. It SHALL stop refreshing while hidden.

#### Scenario: Returning to the tab
- **WHEN** the page has been in a background tab for 10 minutes and the user switches back
- **THEN** both panels are refreshed immediately

#### Scenario: Hidden page
- **WHEN** the page is hidden
- **THEN** it makes no data requests

### Requirement: Last updated time per panel
Each panel SHALL show the London time its data was fetched from the upstream ("Updated 08:14:32").

#### Scenario: Train panel timestamp
- **WHEN** departures fetched at 08:14:32 are shown
- **THEN** the train panel reads "Updated 08:14:32"

### Requirement: Stale data is obvious
A panel SHALL be visibly marked stale (amber, with the word "Stale" and the data's age) when its data
is marked stale by the server or is older than twice its refresh interval (60 seconds for trains, 120
seconds for Tube). A panel with no data SHALL show an error message instead of an empty panel.

#### Scenario: Old train data
- **WHEN** the train data shown was fetched 75 seconds ago
- **THEN** the train panel is marked "Stale · 1 min old"

#### Scenario: Server marks stale
- **WHEN** the server returns Tube data marked stale
- **THEN** the Tube panel is marked stale even if the data is recent

#### Scenario: Browser offline
- **WHEN** the browser loses its connection
- **THEN** the panels keep their last data and become marked stale as it ages

### Requirement: Direction toggle on the page
The train panel SHALL show the current direction (for example "Aylesbury to Marylebone") and a
control to switch to the other direction, behaving as the commute-direction capability defines.
Switching SHALL load the new direction's trains without a full page reload.

#### Scenario: Toggle
- **WHEN** the user taps the direction control at 10:30
- **THEN** the direction changes to "Marylebone to Aylesbury", marked as manually chosen until 11:00, and Marylebone departures are shown

### Requirement: Usable without hover or precise taps
Every expandable row and control SHALL be operable by touch and keyboard, with touch targets at least
44×44 CSS pixels, and expanded state SHALL be exposed to assistive technology.

#### Scenario: Keyboard
- **WHEN** the user tabs to a train row and presses Enter
- **THEN** its calling points expand and the row reports itself as expanded
