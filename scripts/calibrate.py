"""Fit a static court from user-confirmed correspondences, with independent checks."""

import argparse
import json
import cv2
import numpy as np
from metrics.plan import read, require


def solve(data):
    """fit/check rows: [u,v,x,y,z] in decoded pixels and world metres."""
    rows = []
    for name in ("fit", "check"):
        a = np.asarray(data[name], dtype=float)
        require(
            a.ndim == 2 and a.shape[1] == 5 and len(a) > 0 and np.isfinite(a).all(),
            "每组需有效的 [u,v,x,y,z] 点",
        )
        rows.append(a)
    train, test = rows
    a = np.vstack(rows)
    for columns in (a[:, :2], a[:, 2:]):
        require(len(np.unique(columns, axis=0)) == len(a), "标定和留出点不能重复")
    uv = np.ascontiguousarray(train[:, :2])
    xyz = np.ascontiguousarray(train[:, 2:])
    require(
        len(train) >= 4 and np.linalg.matrix_rank(xyz[:, :2] - xyz[0, :2]) == 2,
        "至少四个分散场地控制点",
    )
    if "K" in data:
        K = np.asarray(data["K"], float)
        require(
            K.shape == (3, 3)
            and np.isfinite(K).all()
            and np.allclose(K[2], [0, 0, 1])
            and min(K[0, 0], K[1, 1]) > 0
            and K[0, 1] == K[1, 0] == 0,
            "请提供已去畸变图像的有效内参",
        )
        require(
            len(train) >= 6 and np.linalg.matrix_rank(xyz - xyz[0]) == 3,
            "三维求姿需至少六点，包括非共面的竖直参照",
        )
        ok, r, t = cv2.solvePnP(xyz, uv, K, None, flags=cv2.SOLVEPNP_ITERATIVE)
        require(ok, "无法估计位姿")
        R = cv2.Rodrigues(r)[0]
        projected = a[:, 2:] @ R.T + t.reshape(3)
        require(
            np.all(projected[:, 2] > 0) and (-R.T @ t)[2, 0] > 0,
            "检查世界坐标轴与相机朝向",
        )
        pixels = projected @ K.T
        model = dict(K=K.tolist(), R=R.tolist(), t=t.ravel().tolist())
    else:
        require(np.all(a[:, 4] == 0), "地面单应只接受场地平面上的控制点")
        H, _ = cv2.findHomography(uv, xyz[:, :2], method=0)
        require(H is not None and np.linalg.matrix_rank(H) == 3, "控制点退化")
        model = {"ground_homography": H.tolist()}
        pixels = np.column_stack((a[:, 2:4], np.ones(len(a)))) @ np.linalg.inv(H).T
    require(
        np.isfinite(pixels).all() and np.all(abs(pixels[:, 2]) > 1e-9), "投影不可用"
    )
    delta = np.linalg.norm(pixels[:, :2] / pixels[:, 2:] - a[:, :2], axis=1)
    return dict(
        camera_calibration=model,
        fit_px=delta[: len(train)].round(3).tolist(),
        check_px=delta[len(train) :].round(3).tolist(),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input")
    print(json.dumps(solve(read(cli.parse_args().input)), allow_nan=False, indent=2))
