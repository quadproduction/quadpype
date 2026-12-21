import os

from quadpype.pipeline import publish
from quadpype.settings import get_project_settings
from quadpype.hosts.tvpaint.api.lib import (
    execute_george,
    execute_george_through_file
)
from quadpype.hosts.tvpaint.lib import (
    rename_filepaths_by_frame_start
)

from quadpype.hosts.tvpaint.api.render import TVPaintRenderer

class ExtractOnlyAllowed(publish.Extractor):
    """Extract only layers not marked as hidden."""

    order = publish.Extractor.order + 0.02
    label = "Extract Only Allowed"
    hosts = ["tvpaint"]
    optional = True
    families = ["renderLayer", "review", "render"]

    project_name = os.environ['AVALON_PROJECT']
    project_settings = get_project_settings(project_name)

    enabled = project_settings['tvpaint']['publish']['ExtractOnlyAllowed'].get('enabled', False)

    review_bg = project_settings['tvpaint']['publish']['ExtractSequence'].get(
        'review_bg', [255, 255, 255, 255]
    )
    render_bg = project_settings['tvpaint']['publish']['ExtractSequence'].get(
        'render_bg', [255, 255, 255, 255]
    )

    disable_visiblity_script_template = ("tv_LayerDisplay {layer_id} \"off\"")
    enable_visiblity_script_template = ("tv_LayerDisplay {layer_id} \"on\"")

    def process(self, instance):
        if not self.enabled:
            self.log.info("Extractor is disabled in project settings. Skipping.")
            return

        creator_attributes = instance.data["creator_attributes"]

        mark_for_review = creator_attributes.get("mark_for_review", False)
        if not mark_for_review:
            self.log.info("Instance is not marked for review. Skipping.")
            return

        group_indexes = creator_attributes.get("hidden_group_indexes", [])
        if not group_indexes:
            self.log.info("No group indexes specified. Skipping.")
            return

        group_indexes_to_hide = self._get_hidden_group_indexes(instance, group_indexes)

        self.log.info("Group indexes: {}".format(group_indexes_to_hide))

        hidden_layers = []

        layers = instance.context.data.get("layersData", None)
        assert layers, "Can not get layers in scene."

        visible_layers = [
            layer
            for layer in layers
            if layer["visible"]
        ]

        # Hide layers that belong to the hidden groups
        for layer in visible_layers:
            if not layer["group_id"] in group_indexes_to_hide:
                continue
            self.log.info(
                "Layer {} is marked as hidden and will be extracted.".format(layer["name"])
            )
            self.log.info("Executing George script {}".format(
                self.disable_visiblity_script_template.format(layer_id=layer["layer_id"])
            ))
            execute_george_through_file(
                self.disable_visiblity_script_template.format(layer_id=layer["layer_id"])
            )
            hidden_layers.append(layer)

        # Get all layers and filter out not visible
        filtered_layers = [
            layer
            for layer in visible_layers
            if layer not in hidden_layers
        ]

        # Prepare output
        staging_dir = instance.data["stagingDir"]
        self.log.info("Outputting image to {}".format(staging_dir))

        apply_background = instance.data["creator_attributes"].get(
            "apply_background", "No Operation"
        )

        make_playblast = instance.data["creator_attributes"].get("make_playblast", False)
        export_type = instance.data["creator_attributes"].get("export_type", "scene")
        is_review = instance.data["family"] == "review"

        ignore_layers_transparency = instance.data.get("ignoreLayersTransparency", False)
        if instance.data["creator_identifier"] == "render.scene":
            ignore_layers_transparency = instance.data["creator_attributes"].get(
                "ignore_layers_transparency", False
            )

        # Change scene Start Frame to 0 to prevent frame index issues
        #   - issue is that TVPaint versions deal with frame indexes in a
        #     different way when Start Frame is not `0`
        # NOTE It will be set back after rendering
        scene_start_frame = instance.context.data["sceneStartFrame"]
        execute_george("tv_startframe 0")

        renderer = TVPaintRenderer(
                    logger=self.log,
                    scene_bg_color=instance.context.data["sceneBgColor"],
                    apply_background=apply_background,
                    review_bg=self.review_bg,
                    render_bg=self.render_bg,
                    instance=instance
                )

        if is_review or make_playblast:
            result = renderer.render_review(
                export_type,
                ignore_layers_transparency,
                layers
            )
        else:
            # Render output
            result = renderer.render(
                filtered_layers,
                ignore_layers_transparency
            )

        output_filepaths_by_frame_index, thumbnail_fullpath = result

        execute_george("tv_startframe {}".format(scene_start_frame))
        self.log.info("Scene start frame restored to: {}".format(output_filepaths_by_frame_index))
        # Sequence of one frame
        if not output_filepaths_by_frame_index:
            self.log.warning("Extractor did not create any output.")
            return

        # Change scene frame Start back to previous value
        frame_start = int(instance.data["frameStart"])
        handle_start = instance.context.data["handleStart"]

        output_frame_start = frame_start - handle_start

        if output_frame_start < 0:
            self.log.warning((
                "Frame start with handles has negative value."
                " Changed to \"0\". Frames start: {}, Handle Start: {}"
            ).format(frame_start, handle_start))
            output_frame_start = 0

        repre_files = self._rename_output_files(
                    output_filepaths_by_frame_index,
                    instance.data["calculatedMarkIn"],
                    instance.data["calculatedMarkOut"],
                    output_frame_start
                )

        # Sequence of one frame
        single_file = len(repre_files) == 1
        if single_file:
            repre_files = repre_files[0]
        self.log.info("Renamed output files: {}".format(repre_files))

        new_repre = {
            "name": "png_hidden",
            "ext": "png",
            "files": repre_files,
            "stagingDir": instance.data["stagingDir"],
        }
        instance.data["representations"].append(new_repre)
        self.log.info("Finished processing hidden layers {}.".format(hidden_layers))
        for layer in hidden_layers:
            execute_george_through_file(
                self.enable_visiblity_script_template.format(layer_id=layer["layer_id"])
            )

        self.log.info("Restored hidden layers and saved active document.")

    def _rename_output_files(
            self, filepaths_by_frame, mark_in, mark_out, output_frame_start
        ):
            new_filepaths_by_frame = rename_filepaths_by_frame_start(
                filepaths_by_frame,
                mark_in,
                mark_out,
                output_frame_start,
                suffix="_hidden"
            )

            repre_filenames = []
            for filepath in new_filepaths_by_frame.values():
                repre_filenames.append(os.path.basename(filepath))

            if mark_in < output_frame_start:
                repre_filenames = list(reversed(repre_filenames))

            return repre_filenames

    def _get_hidden_group_indexes(self, instance, group_indexes):
        available_groups = instance.context.data.get("groupsData", [])
        requested_indexes = set(group_indexes)
        include_last_group = -1 in requested_indexes
        requested_indexes.discard(-1)

        if include_last_group and available_groups:
            requested_indexes.add(available_groups[-1]["group_id"])

        return [
            group["group_id"]
            for group in available_groups
            if group["group_id"] in requested_indexes
        ]
