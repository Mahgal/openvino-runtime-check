from openvino import Core

core = Core()
model = core.read_model("model.xml")
