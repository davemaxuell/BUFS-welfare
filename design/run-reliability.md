# Block 5 · Reliable student searches

[Architecture](architecture.md) · [Server options](../playground/README.md#search-limits) · [Offline checks](../output/evaluation-verification/5abc/summary.json)

| Stage | Built | Acceptance check |
| --- | --- | --- |
| 5A · Track | One meter covers goals, research and images. | Cached input counts once. Refresh and Stop preserve known usage. |
| 5B · Finish | Reserve the last step for delivery. Share time and optional spending limits across stages. | Crossing a threshold blocks the next call. Checked answers survive. |
| 5C · Schedule | Two private browser slots and eight waiting places. One active job per browser cookie. | The oldest eligible message starts after cleanup. Retrying an accepted ID reuses its run. |

```mermaid
flowchart LR
  Q[Question ID] --> W[Queue] --> G[Goal]
  W -->|Full| F[Keep draft for retry]
  G --> R[Research] --> C{Enough evidence?}
  C -->|Useful lead and room to search| R
  C -->|Ready or last turn| D[Checked reply]
  G & R --> M[Usage meter]
  M -->|Limit reached before delivery| P[Recheck saved facts]
  P --> A[Partial reply with sources or an explicit gap]
  M --> V[Developer view]
```

The 210-second clock starts with goal extraction. Near a limit, the lead agent uses its next turn to finish. It reserves up to 30 seconds for delivery and estimates the next turn from its latest research usage. Token and dollar thresholds are opt-in. One request can cross either threshold.

If the agent runs out of time, the server rechecks the latest student-facing facts against their source IDs. It lists other quoted findings separately as unchecked, with their links. Private notes and disputed claims stay out. No extra model call is made.

## Offline verification

Two simultaneous Chrome sessions used local pages and scripted replies. One ended at 520 tokens against a 500-token threshold. The other finished at 400 with separate sources. In a 16-client API burst, two started, eight waited and six retried successfully. Each question ran once.
