# FIFO functional coverage

**14/14 bins reached.**

| Goal | Reached | First sequence |
| --- | --- | --- |
| Successful write | Yes | random-001 |
| Successful read | Yes | random-001 |
| Empty to nonempty | Yes | random-001 |
| Nonempty to empty | Yes | random-001 |
| Full reached | Yes | random-001 |
| Full to not full | Yes | random-001 |
| Read attempt while empty | Yes | random-001 |
| Write attempt while full | Yes | random-001 |
| Explicit reset while empty | Yes | random-001 |
| Explicit reset while containing data | Yes | random-001 |
| At least two accepted writes then two accepted reads | Yes | random-003 |
| Simultaneous read and write, both accepted | Yes | random-001 |
| Simultaneous request while empty, write accepted | Yes | random-001 |
| Simultaneous request while full, read accepted | Yes | random-001 |
