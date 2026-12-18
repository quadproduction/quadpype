import os

from quadpype.pipeline import publish
from quadpype.hosts.photoshop import api as photoshop
from quadpype.settings import get_project_settings


class ExtractOnlyAllowed(publish.Extractor):
    """Extract all layers (groups) marked for publish.

    Usually publishable instance is created as a wrapper of layer(s). For each
    publishable instance so many images as there is 'formats' is created.

    Logic tries to hide/unhide layers minimum times.

    Called once for all publishable instances.
    """

    order = publish.Extractor.order - 0.48
    label = "Extract Only Allowed"
    hosts = ["photoshop"]

    families = ["image", "background"]
    formats = ["png", "psd"]
    optional = True

    project_name = os.environ['AVALON_PROJECT']
    project_settings = get_project_settings(project_name)

    enabled = project_settings['photoshop']['publish']['ExtractOnlyAllowed']['enabled']

    def process(self, instance):
        if not self.enabled:
            self.log.info("Extractor is disabled in project settings. Skipping.")
            return

        creator_attributes = instance.data["creator_attributes"]

        mark_for_review = creator_attributes.get("mark_for_review", False)
        if not mark_for_review:
            self.log.info("Instance is not marked for review. Skipping.")
            return

        hidden_colors = creator_attributes.get("hidden_colors", [])
        if not hidden_colors:
            self.log.info("No hidden colors specified. Skipping.")
            return

        self.log.info("Hidden colors: {}".format(hidden_colors))

        stub = photoshop.stub()
        hidden_layers = []
        for layer in instance.data["layers"]:
            if not layer.color_code in hidden_colors:
                continue
            if not layer.visible:
                continue
            self.log.info("Layer {} is marked as hidden and will be extracted.".format(layer.name))
            stub.set_visible(layer.id, False)
            hidden_layers.append(layer)

        staging_dir = instance.data["stagingDir"]
        self.log.info("Outputting image to {}".format(staging_dir))

        files = {}
        representations = []
        active_document = stub.get_active_document_name()
        file_basename = os.path.splitext(
            active_document
        )[0]

        formats = [repre['ext'] for repre in instance.data["representations"]]
        for extension in formats:
            _filename = "{}_hidden.{}".format(file_basename, extension)
            files[extension] = _filename
            self.log.info("Prepared file: {}".format(_filename))
            full_filename = os.path.join(staging_dir, _filename)
            stub.saveAs(full_filename, extension, True)
            self.log.info(f"Extracted: {extension}")
        for extension, filename in files.items():
            representations.append({
                "name": "{}_hidden".format(extension.lower()),
                "ext": extension.lower(),
                "files": filename,
                "stagingDir": staging_dir
            })
        instance.data["representations"].extend(representations)
        self.log.info("Setting representations for instance: {}".format(instance.data["representations"]))

        for layer in hidden_layers:
            stub.set_visible(layer.id, True)

        stub.saveAs(active_document, "psd", True)
        self.log.info("Restored hidden layers and saved active document.")
