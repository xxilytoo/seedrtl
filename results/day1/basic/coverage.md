# FIFO functional coverage

**5/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | basic |
| Successful read | Yes | basic |
| Empty to nonempty | Yes | basic |
| Nonempty to empty | Yes | basic |
| Full reached | No | — |
| Full to not full | No | — |
| Read attempt while empty | No | — |
| Write attempt while full | No | — |
| Explicit reset while empty | No | — |
| Explicit reset while containing data | No | — |
| At least two accepted writes then two accepted reads | Yes | basic |
| Simultaneous read and write, both accepted | No | — |
| Simultaneous request while empty, write accepted | No | — |
| Simultaneous request while full, read accepted | No | — |
