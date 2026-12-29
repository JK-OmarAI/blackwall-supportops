# Implementation map · SupportOps

[Editable graph](diagram.json) · [Dark SVG](workflow-dark.svg) · [Light SVG](workflow-light.svg) · [Architecture SVG](architecture.svg) · [Portfolio SVG](linkedin.svg)

1. [n8n intake](../../n8n/intake.json) routes main output 0 from the authenticated webhook through the HTTP request to the response node. It contains no AI or credential values.
2. [API boundary](../../core.py) validates the operator key, controls response headers and serializes event replays. The dashboard is an independent entry point.
3. [Service](../../main.py) implements classification, ticket assignment, SLA calculation, review and local delivery. The model and mailbox are mocks.
4. [Constraints](../../schema.sql) protect event receipts and one reply per ticket. See the [tests](../../tests/test_ops.py) for failure branches.

The paired diagrams share one editable model rendered with BLACKWALL Visual Architecture V1. SVG preserves labels. PNG embeds the intended appearance. All evidence uses synthetic records.
