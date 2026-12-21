"""Cut mating samples from the exported 1P production parts after housing.py."""
from build123d import export_step, import_step

import housing as H
import params as P


def main():
    for name, x0, x1 in (("tt_base", P.SEAM_X - 12, P.SEAM_X + P.LEDGE + 1),
                         ("key_case", P.SEAM_X, P.SEAM_X + P.LEDGE)):
        part = import_step(H.OUT / f"{name}.step")
        half = P.MAGNET_DY + 10
        sample = part & H.box(x0, x1, P.YC - half, P.YC + half, -1, P.Z_CASE + 1)
        assert sample.is_valid and len(sample.solids()) == 1, name
        export_step(sample, H.OUT / f"joint_{name}.step")
        print(name, sample.bounding_box().size)


if __name__ == "__main__":
    main()
