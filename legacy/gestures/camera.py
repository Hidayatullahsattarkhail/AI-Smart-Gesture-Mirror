import cv2

try:
    import depthai as dai
    DEPTHAI_AVAILABLE = True
except ImportError:
    DEPTHAI_AVAILABLE = False


class CameraSystem:
    """Thin wrapper around a webcam (OpenCV) or an OAK-D camera (DepthAI).

    Frames are returned exactly as the camera delivers them (no flipping);
    the gesture controller handles mirroring when it maps to the screen.
    """

    def __init__(self, use_oakd=False, width=640, height=480, device_id=0):
        self.use_oakd = use_oakd and DEPTHAI_AVAILABLE
        if use_oakd and not DEPTHAI_AVAILABLE:
            print("⚠️ use_oakd is set but 'depthai' is not installed; falling back to webcam")
        self.width = width
        self.height = height
        self.device_id = device_id
        self.cap = None
        self.pipeline = None
        self.device = None
        self.q_rgb = None

        if self.use_oakd:
            try:
                self.init_oakd()
            except Exception as e:
                print(f"⚠️ OAK-D init failed ({e}); falling back to webcam")
                self.use_oakd = False
                self.init_webcam()
        else:
            self.init_webcam()

    def is_open(self):
        if self.use_oakd:
            return self.device is not None
        return self.cap is not None and self.cap.isOpened()

    def init_webcam(self):
        self.cap = cv2.VideoCapture(self.device_id)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if not self.cap.isOpened():
            print(f"❌ ERROR: Could not open webcam (index {self.device_id})!")
        else:
            print(f"✅ Webcam {self.device_id} initialized successfully")

    def init_oakd(self):
        self.pipeline = dai.Pipeline()
        cam_rgb = self.pipeline.create(dai.node.ColorCamera)
        cam_rgb.setPreviewSize(self.width, self.height)
        cam_rgb.setInterleaved(False)
        # BGR so frames match what OpenCV's VideoCapture returns.
        cam_rgb.setColorOrder(dai.ColorCameraProperties.ColorOrder.BGR)

        xout_rgb = self.pipeline.create(dai.node.XLinkOut)
        xout_rgb.setStreamName("rgb")
        cam_rgb.preview.link(xout_rgb.input)

        self.device = dai.Device(self.pipeline)
        self.q_rgb = self.device.getOutputQueue(name="rgb", maxSize=4, blocking=False)
        print("✅ OAK-D camera initialized successfully")

    def get_frame(self):
        if self.use_oakd:
            in_rgb = self.q_rgb.tryGet()
            if in_rgb is not None:
                return in_rgb.getCvFrame()
            return None
        if self.cap is None or not self.cap.isOpened():
            return None
        ret, frame = self.cap.read()
        return frame if ret else None

    def release(self):
        if self.use_oakd:
            if self.device:
                self.device.close()
                self.device = None
        elif self.cap:
            self.cap.release()
            self.cap = None
