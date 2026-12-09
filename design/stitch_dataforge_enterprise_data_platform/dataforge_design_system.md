---
name: "DataForge Enterprise Design System"
description: "A clean, high-precision light-mode enterprise SaaS design system for DataForge ETL & Data Processing Platform."
---

## Overview

DataForge is an enterprise data engineering platform designed for data engineers, analysts, and BI teams. The aesthetic draws inspiration from Linear, Databricks, Airbyte, Vercel, and Supabase: crisp hairlines, generous breathing room, restrained elevation, and high-signal typography with `tabular-nums` for metrics and timestamps.

The interface uses a clean light theme built on a cool slate canvas (`#F8FAFC`) with pure white (`#FFFFFF`) sidebar and card surfaces, anchored by Electric Indigo (`#635BFF`) and Deep Indigo (`#4338CA`) for primary actions and active states. Status hues (Success, Warning, Danger) are reserved strictly for operational states and data quality signals.

## Colors

The color system preserves DataForge's exact brand and surface hexes while providing tonal containers for badges, alerts, and interactive hover states.

- **Brand Primary (`#635BFF`) & Secondary (`#4338CA`):** Used for primary CTAs, active navigation indicators, focus rings, and key data visualizations. For text-on-fill accessibility where white text sits on an interactive button, `primary-accessible` (`#4C42E9`) or `brand-secondary` (`#4338CA`) ensures WCAG AA 4.5:1 contrast.
- **Surfaces (`#F8FAFC` / `#FFFFFF`):** Cool slate `#F8FAFC` forms the application canvas; `#FFFFFF` elevates cards, modals, and the persistent sidebar, separated by `#E2E8F0` 1px borders.
- **Typography (`#172033` / `#64748B`):** Deep slate `#172033` for primary headings, table values, and labels; muted slate `#64748B` for secondary metadata, captions, and inactive icons.
- **Semantic Status:** Success (`#16A34A`), Warning (`#F59E0B`), and Danger (`#DC2626`) paired with soft tonal container backgrounds (`-container` and `on-*-container`) for readable status pills and validation alerts.

```yaml
colors:
  brand-primary: "#635BFF"
  brand-secondary: "#4338CA"
  primary-tint: "#F2EFFF"
  primary-tint-hover: "#E2DFFF"
  on-primary-tint: "#1D00A5"
  success: "#12883E"
  success-container: "#DCFCE7"
  on-success-container: "#003914"
  warning: "#A56A07"
  warning-container: "#FEF3C7"
  on-warning-container: "#472A00"
  danger: "#DC2626"
  danger-container: "#FEE2E2"
  on-danger-container: "#690005"
  info: "#2563EB"
  info-container: "#DBEAFE"
  on-info-container: "#1E3A8A"
  border: "#E2E8F0"
  border-strong: "#CBD5E1"
  light:
    primary: "#4C42E9"
    on-primary: "#FFFFFF"
    secondary: "#4338CA"
    on-secondary: "#FFFFFF"
    background: "#F8FAFC"
    on-background: "#172033"
    surface: "#FFFFFF"
    on-surface: "#172033"
    surface-subtle: "#F1F5F9"
    on-surface-muted: "#64748B"
    outline: "#E2E8F0"
```

## Typography

**Inter** is used across all headline, UI label, and body roles for its crisp geometric clarity and native tabular numeral support. **Spline Sans Mono** is paired for pipeline IDs, SQL/formula expressions, API keys, schema types, and log timestamps.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 44px
    letterSpacing: -0.75px
  display-lg-mobile:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: -0.2px
  title-sm:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: -0.1px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.4px
  mono-sm:
    fontFamily: "Spline Sans Mono"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

DataForge uses a persistent **App Shell** on desktop (`1280px+`) with a collapsible `256px` left sidebar (`72px` collapsed), a `64px` sticky top navigation bar, and a fluid main content canvas (`#F8FAFC`) with `24px` page padding and a `12`-column CSS grid for KPI cards, charts, and data tables. On mobile and tablet (`< 1024px`), the sidebar collapses into a slide-over drawer, multi-column grids stack to 1–2 columns, and tables scroll horizontally inside bordered card containers.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
```

## Elevation & Depth

Hierarchy is established primarily through crisp `1px` `#E2E8F0` hairline borders and surface contrast (`#FFFFFF` cards on `#F8FAFC` canvas), paired with subtle ambient shadows (`0 1px 2px rgba(15, 23, 42, 0.04)`) on cards and elevated `0 10px 25px -5px rgba(15, 23, 42, 0.08)` shadows on dropdowns, popovers, and modals. Avoid heavy drop shadows, glassmorphism, or decorative gradients.

## Shapes

Clean, restrained corner radii unify the workspace: `6px` (`sm`) for inputs, badges, and compact buttons; `8px` (`DEFAULT`) for standard buttons, nav items, and table containers; `12px` (`md`) for dashboard cards and modals; `16px` (`lg`) for auth cards and onboarding containers; and `9999px` (`full`) for status dots, avatars, and pill toggles.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp and functional: `120ms ease-out` for button hover, nav active state, and border focus changes; `200ms cubic-bezier(0.16, 1, 0.3, 1)` for modals, drawers, and dropdown menus. No decorative looping animations; status indicators use static dots except for active running job spinners.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.16, 1, 0.3, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

Copy is direct, technical, and action-oriented. Use sentence case for page titles, section headers, table headers, and button labels (`Upload dataset`, `Run pipeline`, `Export CSV`). Keep KPI labels concise and pair every metric, timestamp, and row count with `tabular-nums`. Empty, loading, and error states always explain what happened and provide a concrete next action (`Retry run`, `Upload your first dataset`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
