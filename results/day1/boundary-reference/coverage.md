# FIFO functional coverage

**10/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | boundaries |
| Successful read | Yes | boundaries |
| Empty to nonempty | Yes | boundaries |
| Nonempty to empty | Yes | boundaries |
| Full reached | Yes | boundaries |
| Full to not full | Yes | boundaries |
| Read attempt while empty | Yes | boundaries |
| Write attempt while full | Yes | boundaries |
| Explicit reset while empty | No | — |
| Explicit reset while containing data | No | — |
| At least two accepted writes then two accepted reads | No | — |
| Simultaneous read and write, both accepted | No | — |
| Simultaneous request while empty, write accepted | Yes | boundaries |
| Simultaneous request while full, read accepted | Yes | boundaries |
