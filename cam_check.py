"""Quick check: does each camera give a picture? python cam_check.py"""
import cv2

for i in (0, 1, 2):
    c = cv2.VideoCapture(i, cv2.CAP_DSHOW)
    c.set(3, 1280)
    c.set(4, 800)
    ok, f = False, None
    for _ in range(10):
        ok, f = c.read()
    print(f"camera {i}: opened={c.isOpened()} frame={ok} size={f.shape[1]}x{f.shape[0] if ok else ''}" if ok
          else f"camera {i}: opened={c.isOpened()} frame=False")
    c.release()
