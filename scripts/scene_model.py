"""Lower the pinned PP-MobileSeg graph to a fixed 512px Core ML program.

Only the operators and constants of this export are supported. Interpolate logits
at half scale to preserve small details. Transfer only labels to Blood.
"""
import coremltools as ct
from coremltools.converters.mil import Builder as mb
import numpy as np
import onnx


def layer(node, args):
    op = node.op_type
    a = {k.name: onnx.helper.get_attribute_value(k) for k in node.attribute}
    if op == 'Constant':
        return onnx.numpy_helper.to_array(a['value'])
    x = args[0]
    if op == 'Shape':
        return np.array(x.shape, dtype=np.int32)
    if op == 'Slice':
        assert args[3].item() == 0
        return x[args[1].item():args[2].item()]
    if op == 'Concat':
        if a['axis'] == 0:
            return np.concatenate(args)
        return mb.concat(values=args, axis=a['axis'])
    if op == 'Resize':
        assert a['coordinate_transformation_mode'] == b'half_pixel' and a['mode'] == b'linear'
        if isinstance(x, np.ndarray):
            size = int(args[3][-1])
            pts = (np.arange(size) + .5) * x.shape[-1] / size - .5
            return np.array([[np.interp(pts, np.arange(len(v)), v) for v in row] for row in x], np.float32)
        return mb.resize_bilinear(x=x, target_size_height=int(args[3][-2]),
                                  target_size_width=int(args[3][-1]), sampling_mode='UNALIGN_CORNERS')
    if op == 'Conv':
        return mb.conv(x=x, weight=args[1], bias=args[2] if len(args) > 2 else None,
                       strides=a['strides'], dilations=a['dilations'], groups=a['group'],
                       pad_type='custom', pad=[a['pads'][k] for k in (0, 2, 1, 3)])
    if op == 'BatchNormalization':
        return mb.batch_norm(x=x, gamma=args[1], beta=args[2], mean=args[3],
                             variance=args[4], epsilon=a['epsilon'])
    if op == 'Clip':
        return mb.clip(x=x, alpha=float(args[1]), beta=float(args[2]))
    if op == 'Reshape':
        return mb.reshape(x=x, shape=args[1].astype(np.int32))
    if op == 'ReduceMean':
        return mb.reduce_mean(x=x, axes=a['axes'], keep_dims=bool(a['keepdims']))
    if op == 'GlobalAveragePool':
        return mb.reduce_mean(x=x, axes=[2, 3], keep_dims=True)
    if op == 'Transpose':
        return mb.transpose(x=x, perm=a['perm'])
    if op == 'Softmax':
        return mb.softmax(x=x, axis=a['axis'])
    if op == 'HardSigmoid':
        return mb.sigmoid_hard(x=x, alpha=a['alpha'], beta=a['beta'])
    if op in ('Add', 'Mul', 'MatMul'):
        return {'Add': mb.add, 'Mul': mb.mul, 'MatMul': mb.matmul}[op](x=x, y=args[1])
    if op == 'HardSwish':
        return mb.mul(x=x, y=mb.sigmoid_hard(x=x, alpha=1/6, beta=0.5))
    if op in ('Relu', 'Sigmoid'):
        return {'Relu': mb.relu, 'Sigmoid': mb.sigmoid}[op](x=x)
    raise ValueError(op)


def convert(source, output):
    graph = onnx.load(source).graph
    assert graph.node[-1].op_type == 'Resize'

    @mb.program(input_specs=[mb.TensorSpec(shape=(1, 3, 512, 512))], opset_version=ct.target.macOS15)
    def scene(image):
        mean = np.array([.485, .456, .406], np.float32).reshape(1, 3, 1, 1)
        std = np.array([.229, .224, .225], np.float32).reshape(1, 3, 1, 1)
        rgb = mb.mul(x=mb.sub(x=image, y=mean), y=1 / std)
        values = {graph.input[0].name: rgb}
        for node in graph.node[:-1]:
            values[node.output[0]] = layer(node, [values[i] for i in node.input])
        logits = values[graph.node[-1].input[0]]
        assert logits.shape == (1, 150, 64, 64)
        logits = mb.resize_bilinear(x=logits, target_size_height=256, target_size_width=256,
                                    sampling_mode='UNALIGN_CORNERS')
        return mb.reduce_argmax(x=logits, axis=1, keep_dims=False, name='labels')

    model = ct.convert(scene, minimum_deployment_target=ct.target.macOS15,
                       inputs=[ct.ImageType(name='image', shape=(1, 3, 512, 512), scale=1/255)],
                       compute_precision=ct.precision.FLOAT16, skip_model_load=True)
    model.save(str(output))
