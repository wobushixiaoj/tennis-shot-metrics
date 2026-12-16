"""Calibrated local geometry for observations made on a single static camera.
This produces candidates for review, never silently fills a shot plan.
"""

import argparse, json
import numpy as np
from metrics.plan import read, require


def unit(a):
    n = np.linalg.norm(a)
    require(n > 1e-9, "方向退化")
    return a / n


class Camera:
    def __init__(self, params):
        self.K, self.R, self.t = [np.asarray(params[k], float) for k in ("K", "R", "t")]
        require(
            self.K.shape == self.R.shape == (3, 3) and self.t.shape == (3,),
            "检查相机参数形状",
        )
        require(
            np.allclose(self.R.T @ self.R, np.eye(3), atol=1e-4)
            and np.linalg.det(self.R) > 0,
            "检查相机旋转",
        )
        self.eye = -self.R.T @ self.t

    def ray(self, uv):
        return self.R.T @ np.linalg.solve(self.K, [*uv, 1.0])

    def intersect(self, uv, axis, position):
        direction = self.ray(uv)
        require(abs(direction[axis]) > 1e-9, "像素射线平行于目标平面")
        step = (position - self.eye[axis]) / direction[axis]
        require(step > 0, "交点在相机背后")
        return self.eye + direction * step

    def window(self, samples, aspects=(1.17, 1.28, 1.40)):
        """Keep native exposures separate, including both possible face normals.
        Bounds reflect aspect and one-pixel landmark sensitivity, not a confidence interval.
        """
        results = []
        for sample in samples:
            frame, marks = sample["frame"], np.asarray(sample["hoop"], float)
            require(
                type(frame) is int
                and frame >= 0
                and (not results or frame > results[-1]["frame"]),
                "近触球原帧须递增",
            )
            require(
                marks.shape == (8,) and np.isfinite(marks).all(),
                "检查拍框与拍柄的八个坐标",
            )
            try:
                base = np.array([self.hoop(marks, k) for k in aspects])
                perturbations = [base.ravel()]
                for delta in np.concatenate((np.eye(8), -np.eye(8))):
                    perturbations.append(
                        [a for k in aspects for a in self.hoop(marks + delta, k)]
                    )
                angles = np.concatenate(perturbations)
                results.append(
                    dict(
                        frame=frame,
                        candidates=base.round(2).tolist(),
                        limits=[
                            round(float(angles.min()), 2),
                            round(float(angles.max()), 2),
                        ],
                    )
                )
            except (ValueError, np.linalg.LinAlgError) as exc:
                results.append(dict(frame=frame, unresolved=str(exc)))
        return results

    def repeat(self, entry):
        """Two independent readings of the very same exposure. Never average across frames."""
        frame = entry["frame"]
        limits = []
        for field in ("hoop", "repeat_hoop"):
            item = self.window([dict(frame=frame, hoop=entry[field])])[0]
            limits.append(item.get("limits"))
        common = None
        if all(limits):
            lo = max(a[0] for a in limits)
            hi = min(a[1] for a in limits)
            if lo <= hi and all(a[0] * a[1] > 0 for a in limits):
                common = [lo, hi]
        return dict(frame=frame, limits=limits, consistent_range=common)

    def estimate(self, obs):
        result = {}
        if "impact" in obs:
            xy = obs["impact"]
            result["height_m"] = [
                float(self.intersect(xy, 1, y)[2]) for y in obs["contact_depths_m"]
            ]
        if "bounce" in obs:
            point = self.intersect(obs["bounce"], 2, 0.0335)
            require(point[1] >= 0, "应为回球在对场的首跳")
            result["landing_xy_m"] = point[:2].tolist()
        if "crossing" in obs:
            ball, tape = [self.intersect(v, 1, 0.0) for v in obs["crossing"]]
            result["crossing_lateral_difference_m"] = float(abs(ball[0] - tape[0]))
            result["clearance_m"] = float(ball[2] - tape[2])
        if "launch_points" in obs:
            a, b = [self.intersect(uv, 1, y) for uv, y in obs["launch_points"]]
            require(b[1] > a[1], "检查向前的离拍观测")
            v = b - a
            result["early_chord_degrees"] = float(
                np.degrees(np.arctan2(v[2], np.linalg.norm(v[:2])))
            )
        if "face_window" in obs:
            result["face_window"] = self.window(
                obs["face_window"], obs.get("aspects", [1.17, 1.28, 1.40])
            )
            repeats = [self.repeat(q) for q in obs["face_window"] if "repeat_hoop" in q]
            if repeats:
                result["repeat_check"] = repeats
        if "hoop" in obs:
            result["face_candidates_degrees"] = [
                self.hoop(obs["hoop"], aspect)
                for aspect in obs.get("aspects", [1.17, 1.28, 1.40])
            ]
        return result

    def hoop(self, marks, aspect):
        # Undo the local projection of the apparent hoop ellipse. Both mirror
        # solutions survive. A later net height must never break the tie.
        tx, ty, bx, by, left, right, hx, hy = marks
        require(by - ty >= 9 and right - left >= 2 and aspect > 1, "拍框太小或短轴不清")
        center = np.array([tx + bx, ty + by]) * 0.5
        a = np.array([bx - tx, by - ty]) * 0.5
        b = np.array([right - left, 0]) * 0.5
        ellipse = np.outer(a, a) + np.outer(b, b)
        ray = unit(np.linalg.solve(self.K, [*center, 1.0]))
        ex = unit(np.cross([0, 1, 0], ray))
        ey = unit(np.cross(ray, ex))
        axis = np.stack([ex, ey], axis=1)
        Q = self.K @ axis
        v = self.K @ ray
        inv = np.linalg.inv((Q[:2] * v[2] - np.outer(v[:2], Q[2])) / v[2] ** 2)
        S = inv @ ellipse @ inv.T
        major = unit(inv @ (center - [hx, hy]))
        major = major / np.sqrt(major @ np.linalg.solve(S, major))
        val, vec = np.linalg.eigh(S - np.outer(major, major))
        minor = vec[:, 1] * np.sqrt(max(0, val[1]))
        V, D, _ = np.linalg.svd(np.column_stack((major / aspect, minor)))
        z = np.clip(D[1] / D[0], 0, 1)
        normal = axis @ V[:, 1] * np.sqrt(1 - z * z)
        angles = []
        for d in (z, -z):
            n = self.R.T @ (normal + d * ray)
            if n[1] < 0:
                n = -n
            angles.append(float(np.degrees(np.arcsin(np.clip(n[2], -1, 1)))))
        return angles


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    data = read(parser.parse_args().input)
    camera = Camera(data["camera"])
    print(
        json.dumps(
            [camera.estimate(s) for s in data["observations"]],
            allow_nan=False,
            indent=2,
        )
    )
