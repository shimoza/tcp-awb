"""C-43: `awb images release` into a project folder with no input/ makes input/ of the project group too, with g+rX,
so the work user reaches the pictures."""
from __future__ import annotations

import os
import stat

from awb import images
from tests.test_images_release_group import _other_group


def test_a_new_input_folder_takes_the_group_of_the_project_folder(tmp_path):
    gid = _other_group()
    project = tmp_path / "tcp-q7m4"
    project.mkdir()
    os.chown(project, -1, gid)
    images._land_in_project(project, "F-AB12", [(1, "img-001.png", b"\x89PNG-invented")])
    st = (project / "input").stat()
    assert st.st_gid == gid and stat.S_IMODE(st.st_mode) & 0o050 == 0o050 and not stat.S_IMODE(st.st_mode) & 0o007
