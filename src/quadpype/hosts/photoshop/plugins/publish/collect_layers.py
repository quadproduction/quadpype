import pyblish.api

from quadpype.hosts.photoshop import api as photoshop


class CollectLayers(pyblish.api.ContextPlugin):
    """Collect layers from the current Photoshop document."""

    label = "Collect Layers"
    order = pyblish.api.CollectorOrder
    hosts = ["photoshop"]
    families = ["image"]
    order = pyblish.api.CollectorOrder + 0.2

    def process(self, context):
        stub = photoshop.stub()
        layer_items = stub.get_layers()
        context.data["layers"] = layer_items
        for instance in context:
            instance.data["layers"] = layer_items
            self.log.info("Collected layers for instance: {}".format(instance.data["layers"]))
