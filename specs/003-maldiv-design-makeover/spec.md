# Feature Specification: Mal.Div Apple-Principles Design Makeover

**Feature Branch**: `003-maldiv-design-makeover`

**Created**: 2026-12-04

**Status**: Draft

**Input**: User description: "Mal.Div first (recommended). Full Apple-principles makeover of app/ only: redesign tokens, type scale, depth, glass surfaces, and the full motion set across landing → browse → detail → drawers. Impeccable drives the audit/polish, firecrawl-market-research supplies competitive positioning and copy evidence, Archify produces a 'how Mal.Div works' explainer page, Anatomy contributes one isometric explainer of the shelf/market flow. Smallest scope where 'full makeover' is literally true, and it's deployable on the existing static host."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - First-time visitor understands the market at a glance (Priority: P1)

A person lands on Mal.Div from a link or search result. Within the first screen they understand what the site is for, that prices are in MVR, and how to start finding an item. The opening view leads with the purpose and a single obvious way in, rather than a wall of choices.

**Why this priority**: This is the entry point to every other journey. If the first screen does not communicate the value and the next action, none of the deeper design work is seen.

**Independent Test**: Show the landing view to a first-time visitor and ask them to say what the site offers and what they would tap to find a camera. They answer correctly and reach a result list without instruction.

**Acceptance Scenarios**:

1. **Given** a first visit on a desktop-width screen, **When** the landing view finishes opening, **Then** the marketplace purpose, the MVR price note, and the primary search control are all visible without scrolling.
2. **Given** a first visit on a narrow phone screen, **When** the landing view finishes opening, **Then** the same three elements are visible without horizontal scrolling and the search control is reachable by touch.
3. **Given** a visitor enters a keyword, **When** results appear, **Then** the visual treatment makes the active state clear and the result list reads as the continuation of the same page.

---

### User Story 2 - Scanning shelves and listings stays calm and legible (Priority: P1)

A shopper moves from results into a shelf, scans listing cards, and opens a listing detail. Condition is visible before price, unknown facts are stated as unknown, and depth and layering tell the shopper what is clickable and what is currently in focus.

**Why this priority**: The product promise is "scan before scroll". The makeover succeeds or fails here, on the screens where visitors spend most of their time.

**Independent Test**: Ask a shopper to compare two similar listings on condition and price and choose one; observe that they can do so without opening both, and that no fabricated seller or island detail is present.

**Acceptance Scenarios**:

1. **Given** a result list, **When** the shopper scans it, **Then** condition, price, and seller (or the explicit absence of a seller) are readable in a consistent order on every card.
2. **Given** a listing whose source did not state an island or seller, **When** the detail view is shown, **Then** the interface says the fact is not stated rather than supplying a plausible value.
3. **Given** a listing whose price could not be parsed, **When** the detail view is shown, **Then** the price is presented as "Ask price" without an invented number.
4. **Given** a long title or a large result set, **When** the view reflows, **Then** text remains readable and no control overlaps another.

---

### User Story 3 - Overlays and controls feel intentional and work without a pointer (Priority: P2)

A visitor saves an item, adds it to the cart, or opens the sell form. The overlay enters and leaves with a brief, purposeful transition, keeps focus where the visitor expects it, and can be completed and dismissed with a keyboard alone.

**Why this priority**: These are the moments where motion and depth are most useful and most likely to become distracting or inaccessible. They are the clearest test that the makeover did not trade usability for polish.

**Independent Test**: With a keyboard only, open each overlay, move through its controls, close it with Escape, and confirm focus returns to the control that opened it.

**Acceptance Scenarios**:

1. **Given** a keyboard-only visitor, **When** an overlay opens, **Then** focus moves into it, stays within it until dismissed, and returns to the triggering control on dismissal.
2. **Given** a visitor who has asked their system to reduce motion, **When** any overlay, list, or section changes state, **Then** all information still appears, with no non-essential movement.
3. **Given** an overlay is open, **When** the visitor presses Escape or activates the close control, **Then** the overlay leaves and the underlying view is unchanged.

---

### User Story 4 - A curious visitor can see how the market works (Priority: P3)

A visitor who does not know where listings come from opens a short, visual explanation of the path from source listing to shelf to detail page. One illustrated view makes the shelf/market flow understandable at a glance.

**Why this priority**: It builds trust in the "real listings, honestly organised" positioning, but it is not needed to complete the core shopping task.

**Independent Test**: Open the explanation from the landing view, follow it to the end, and return to browsing without losing the current search state.

**Acceptance Scenarios**:

1. **Given** a visitor on the landing view, **When** they choose the "how it works" entry, **Then** a short explanation shows how a listing moves from source data into a shelf and then into a detail view.
2. **Given** the explanation is open, **When** the visitor views the illustrated shelf/market flow, **Then** the stages and their order are identifiable from the illustration alone.
3. **Given** the visitor closes the explanation, **When** they return to browsing, **Then** their previous search or shelf selection is still in place.

---

### Edge Cases

- Source data states no seller, no island, or no reliable price: the interface says "not stated" or "Ask price"; it never fills the gap with a guess.
- The visitor's system requests reduced motion, high contrast, or dark appearance: content, hierarchy, and controls remain complete and usable.
- Images fail to load or the connection is slow: text, price, condition, and controls still carry the full task; no layout collapses.
- A name is very long, a price is unusually large, or a shelf contains hundreds of listings: the layout still reflows without clipping or overlapping controls.
- The visitor changes orientation or resizes from desktop to 390 px while an overlay is open: the overlay remains operable and focused.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The landing view MUST show the marketplace purpose, the MVR price note, and the primary entry to search above the fold at both desktop and 390 px widths.
- **FR-002**: All four view groups (landing, browse, detail, overlays) MUST share one documented visual specification covering colour, type scale and weight, spacing, corner radius, elevation, and motion timing, so a change in one place does not diverge from another.
- **FR-003**: Listing presentation MUST show condition before price, and MUST state "not stated" or "Ask price" wherever the source data lacks a seller, island, or parsed price.
- **FR-004**: Visual depth MUST distinguish foreground actions from background content through layering and translucency while keeping body text at WCAG 2.2 AA contrast in light and dark appearances.
- **FR-005**: Every conditional appearance MUST have a matching departure, and list entrances MUST use a consistent stagger interval between 0.05 and 0.10 seconds; a visitor who requests reduced motion MUST still receive all information without non-essential movement.
- **FR-006**: Overlays MUST be operable by keyboard alone, contain focus while open, close via a visible control and the Escape key, and restore focus to the control that opened them.
- **FR-007**: A short "how Mal.Div works" explanation MUST be reachable from the landing view, MUST describe the path from source listing to shelf to detail, and MUST include one isometric illustration of that flow.
- **FR-008**: Public-facing copy MUST rest on dated, sourced competitive research, and MUST NOT claim an island, seller identity, price, testimonial, or commercial result that the available evidence does not support.
- **FR-009**: The makeover MUST preserve every existing visitor capability — search, shelf filters, sorting, saved items, cart, sell form, and navigation between sections — and MUST NOT remove access to any current section.
- **FR-010**: An independent quality audit of the redesigned views MUST be run and its findings resolved before the makeover is considered complete.

### Key Entities *(include if feature involves data)*

- **Listing**: An imported marketplace item with a title, condition, price (possibly unparseable), seller (possibly unstated), and local image. It is the object shown in cards and detail views.
- **Shelf**: A grouping of listings by category; the primary way a visitor browses and the unit illustrated in the explainer.
- **Evidence source**: A dated public source used to support positioning or copy claims; each claim traces back to one of these or to the imported listing data.
- **Visual specification**: The single documented set of colour, type, spacing, radius, elevation, and motion values shared by all views.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a test with five first-time visitors, at least four can state what Mal.Div offers and reach a relevant result within 30 seconds of opening the landing view.
- **SC-002**: An automated accessibility audit of landing, browse, detail, and overlay states reports zero WCAG 2.2 AA violations, and 100% of interactive controls are reachable and operable by keyboard.
- **SC-003**: All four view groups reflow without horizontal scrolling or overlapping controls at 390 px and 1440 px widths, including with an overlay open.
- **SC-004**: With reduced motion enabled, every view still exposes the same information and controls, with zero non-essential transitions or movement.
- **SC-005**: Each main view reaches its first useful render in under two seconds on a standard broadband connection with the existing local images.
- **SC-006**: A review of all public-facing copy finds zero unsupported factual claims; every positioning claim cites a dated source or traces to imported listing data.
- **SC-007**: All ten functional requirements are demonstrably satisfied in the four view groups, with no regression in the preserved capabilities of FR-009.

## Assumptions

- Scope is the Mal.Div front end only; the separate spatial guide and courier utility are out of scope for this feature.
- "Apple design principles" means clarity, deference to content, depth through hierarchy rather than ornament, and intentional motion — as applied to a web marketplace, not a literal mobile-platform control surface.
- The existing imported listings, their photographs, the current hosting arrangement, and items a visitor creates for themselves are reused; no new listing collection or data service is introduced.
- The quality audit is performed with the Impeccable review vocabulary against the existing product context, and its findings are resolved in this feature.
- Competitive positioning evidence is gathered from public web sources via market research; no credentialed advertising or analytics account is assumed available.
- The explainer and isometric illustration are new visitor-facing views inside the same site, reachable from the landing view and dismissible without losing state.
- The Blender skill family is not installed in this environment and the parametric CAD toolchain does not apply to a web marketplace; neither contributes an artifact to this feature.
- Dark appearance and high-contrast preferences are handled as part of the depth and contrast work, not as a separate theming project.
