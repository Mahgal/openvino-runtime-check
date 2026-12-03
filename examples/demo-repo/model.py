import openvino as ov

# undefined was the old "infer the type" marker
element_type = ov.Type.undefined
shape = ov.PartialShape([-1, 3, 224, 224])
