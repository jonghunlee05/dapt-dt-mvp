# DAPT MVP

This folder contains implementation-facing MVP decisions, demo scripts, and acceptance notes derived from the Jira backlog.

## Ticket Artifacts

| Ticket | Artifact | Status |
| --- | --- | --- |
| DAPT-MVP-001 | [First Supported Domain and Demo Scenario](./DAPT-MVP-001-domain-and-demo.md) | Approved |
| DAPT-MVP-002 | [Golden Battery Paper Benchmark Set](./DAPT-MVP-002-golden-benchmark.md) | Ready for pipeline development |
| DAPT-MVP-003 | [Backend Skeleton, Database, and Local Dev Stack](./DAPT-MVP-003-backend-skeleton.md) | Ready for review |
| DAPT-MVP-004 | [PDF Upload and Paper Registry](./DAPT-MVP-004-pdf-upload-registry.md) | Ready for review |
| DAPT-MVP-005 | [PDF to Document AST](./DAPT-MVP-005-document-ast.md) | Ready for review |
| DAPT-MVP-006 | [Section Classification](./DAPT-MVP-006-section-classification.md) | Ready for review |
| DAPT-MVP-007 | [Experiment Intermediate Representation](./DAPT-MVP-007-experiment-ir.md) | Ready for review |
| DAPT-MVP-029 | [Local LLM Runtime and Provider Gateway](./DAPT-MVP-029-provider-gateway.md) | Ready for review |

## Current MVP Scope

The MVP starts with lithium-ion battery electrode/cell performance papers. The first demo path is:

`paper PDF -> extracted experiment -> battery simulation -> replication score -> editable parameter sandbox -> before/after comparison`
