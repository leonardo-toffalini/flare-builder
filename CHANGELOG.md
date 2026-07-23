# Changelog

All notable changes to this project are documented in this file.

## 0.2.0

HTML5 / madbuild parity improvements for topic body emit and site chrome.

- Expand MadCap xrefs with target `{paratext}`, self-href rewriting, and
  degrade to a span when the target topic is outside the HTML5 output set
- Align condition handling: keep unselected-but-not-excluded tags with
  `data-mc-conditions`; expand `MadCap:conditionalText` like madbuild
- Improve snippet expansion (path retargeting, snippetText flatten) and
  code-snippet formatting toward madbuild
- Topic `<title>` from body `h1` (autonumber omitted); topic-level meta tags;
  table stylesheet links with source-body fallback when tables are conditioned out
- Tighten proxy/front-matter path detection so content topics named `*proxy*`
  are not skipped
- Preserve HTML-valued variables (inner markup) when loading variable sets
- Expand unit and structure/content parity tests; markdown one-to-one compare
  is optional via the `parity` dependency group

## 0.1.0

Initial public release: build Flare `.fltar` / `.flbat` targets to HTML5
WebHelp2-shaped sites and PDFs without MadCap Flare / `madbuild`.
