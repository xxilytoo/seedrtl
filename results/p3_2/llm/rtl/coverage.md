# FIFO functional coverage

**10/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | llm-001 |
| Successful read | Yes | llm-001 |
| Empty to nonempty | Yes | llm-001 |
| Nonempty to empty | Yes | case-006 |
| Full reached | Yes | llm-001 |
| Full to not full | Yes | llm-001 |
| Read attempt while empty | No | — |
| Write attempt while full | Yes | llm-001 |
| Explicit reset while empty | No | — |
| Explicit reset while containing data | Yes | case-006 |
| At least two accepted writes then two accepted reads | No | — |
| Simultaneous read and write, both accepted | Yes | llm-001 |
| Simultaneous request while empty, write accepted | No | — |
| Simultaneous request while full, read accepted | Yes | llm-001 |
