Zombie Game 1.0
A Python and PostgreSQL simulation that places humans and zombies on a 2D map and follows their movement, combat, and survival. The project explores object-oriented programming, database persistence, and parallel event processing through a simulated zombie outbreak.

This repository preserves the project's development from an early terminal prototype to the final version with a graphical interface, browser playback, and configurable simulation features.

Start with the final version. The setup instructions below apply to that folder.
Development history
Stage	Folder	Main focus
Prototype	Prototype	Early terminal simulation using population inputs, random combat rolls, and health calculations.
Alpha	zombie-simulatio-alpha	Individual agents, grid movement, PostgreSQL records, and threaded work for agent creation, movement planning, and database updates.
Beta	zombie-simulation-beta	Sector-based simulation, a graphical interface, HTML playback, and configurable parallel processing.
Final	zombie-simulation-updated 1	Expanded survivor and zombie behavior, improved database operations, configurable features, and saved run summaries.


The earlier folders are retained for comparison. Each version has its own files and setup requirements.
Main features
- Human and zombie agents: Each agent has its own health, speed, position, and combat statistics.
- Movement and combat: Agents locate enemies and move within the map. Humans use ranged weapons, while zombies close in to attack.
- Infection: A human killed by a zombie has a configurable chance to turn into a zombie.
- Varied agents: Zombie mutations, human weapon types, survivor modifiers, and rare super agents affect encounters.
- Survivor behavior: Optional retreat, grouping, and focus fire change how humans respond to nearby enemies.
- Champions: Survivors of a completed run can carry over into the next simulation and receive upgrades.
- Database persistence: PostgreSQL stores agent information and updated simulation state.
- Multiple ways to run: Use the graphical interface, terminal menu, or command-line options.
- Browser playback: Generate a self-contained HTML player with playback controls and a visual view of the simulation.
- Repeatable experiments: Set a random seed and save a text summary of the results.
Requirements
- Python; Python 3.14 is the development version identified in the final version's documentation.
- A running PostgreSQL server and valid login details.
- The packages in the final version's requirements.txt:
  - psycopg[binary] for PostgreSQL access.
  - numpy for optional nearest-enemy acceleration.
  - TKinterModernThemes for the optional GUI theme.
- Tkinter for the graphical interface. The terminal menu is available when a graphical interface cannot be opened.
PostgreSQL and Psycopg are required to run the simulation. NumPy and the theme package have runtime fallbacks.
