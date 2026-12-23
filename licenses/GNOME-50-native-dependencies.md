# GNOME Platform 50 native dependencies

NarratorVerse uses `org.gnome.Platform/x86_64/50`, distributed separately by Flathub. The checked runtime commit is `c82961acd1b26075a73bb98ccffcbee2f6d7ce52bbd0888bdf616b0b073e06a0`.

The package does not contain copies of the GCC runtime libraries or FFmpeg. The Python packages and native programs load `libgomp.so.1`, `libgfortran.so.5`, `libstdc++.so.6` and `libgcc_s.so.1` from the platform. OpenCV is built without FFmpeg.

Flathub publishes the sources of the platform: [Flathub runtime source manifests](https://docs.flathub.org/docs/for-users/finding-sources).
