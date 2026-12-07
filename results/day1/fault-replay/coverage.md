# FIFO functional coverage

**3/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | boundaries |
| Successful read | No | — |
| Empty to nonempty | Yes | boundaries |
| Nonempty to empty | No | — |
| Full reached | No | — |
| Full to not full | No | — |
| Read attempt while empty | Yes | boundaries |
| Write attempt while full | No | — |
| Explicit reset while empty | No | — |
| Explicit reset while containing data | No | — |
| At least two accepted writes then two accepted reads | No | — |
| Simultaneous read and write, both accepted | No | — |
| Simultaneous request while empty, write accepted | No | — |
| Simultaneous request while full, read accepted | No | — |
