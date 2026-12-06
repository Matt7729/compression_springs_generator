# Compression Spring 3D STEP Generator

An interactive web application built with **Streamlit** and **CadQuery** that generates ready-to-use 3D CAD models (`.step` format) for compression springs directly in the browser.

## Features
- **Multiple Wire Sections:** Supports both **circular** wire sections and **rectangular / special** sections.
- **Flexible Geometric Inputs:** Configure outer or inner diameter, free length ($L_0$), total number of coils ($n_t$), active pitch, and optional reference load lengths ($L_1$, $L_2$).
- **End & Grinding Configurations:** Choose between open or closed ends, ground or unground, with customizable end coils per side and grinding percentage.
- **Direct Browser Download:** Generates the 3D geometry on the fly and lets users download the `.step` file directly to their local Downloads folder without installing any software.

## Tech Stack
- **Python 3.10**
- **CadQuery** (3D parametric CAD modeling and STEP export)
- **Streamlit** (Web user interface)
