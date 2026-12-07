# FIFO functional coverage

**14/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | basic |
| Successful read | Yes | basic |
| Empty to nonempty | Yes | basic |
| Nonempty to empty | Yes | basic |
| Full reached | Yes | boundaries |
| Full to not full | Yes | boundaries |
| Read attempt while empty | Yes | boundaries |
| Write attempt while full | Yes | boundaries |
| Explicit reset while empty | Yes | reset |
| Explicit reset while containing data | Yes | reset |
| At least two accepted writes then two accepted reads | Yes | basic |
| Simultaneous read and write, both accepted | Yes | mixed |
| Simultaneous request while empty, write accepted | Yes | boundaries |
| Simultaneous request while full, read accepted | Yes | boundaries |
