# FIFO functional coverage

**14/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | case-001 |
| Successful read | Yes | case-001 |
| Empty to nonempty | Yes | case-001 |
| Nonempty to empty | Yes | case-001 |
| Full reached | Yes | case-001 |
| Full to not full | Yes | case-003 |
| Read attempt while empty | Yes | case-001 |
| Write attempt while full | Yes | case-003 |
| Explicit reset while empty | Yes | case-002 |
| Explicit reset while containing data | Yes | case-002 |
| At least two accepted writes then two accepted reads | Yes | case-006 |
| Simultaneous read and write, both accepted | Yes | case-001 |
| Simultaneous request while empty, write accepted | Yes | case-001 |
| Simultaneous request while full, read accepted | Yes | case-004 |
