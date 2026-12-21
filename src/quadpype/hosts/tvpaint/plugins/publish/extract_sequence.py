import os
import pyblish.api

from quadpype.hosts.tvpaint.api.plugin import (
    TVPaintReviewType
)
from quadpype.hosts.tvpaint.api.lib import (
    execute_george,
)
from quadpype.hosts.tvpaint.api.render import TVPaintRenderer
from quadpype.hosts.tvpaint.lib import (
    rename_filepaths_by_frame_start,
)


class ExtractSequence(pyblish.api.Extractor):
    label = "Extract Sequence"
    hosts = ["tvpaint"]
    families = ["review", "render"]

    # Modifiable with settings
    review_bg = [255, 255, 255, 255]
    render_bg = [255, 255, 255, 255]

    def process(self, instance):
        self.log.info(
            "* Processing instance \"{}\"".format(instance.data["label"])
        )

        # Get all layers and filter out not visible
        layers = instance.data["layers"]
        filtered_layers = [
            layer
            for layer in layers
            if layer["visible"]
        ]
        layer_names = [str(layer["name"]) for layer in filtered_layers]
        if not layer_names:
            self.log.info(
                "None of the layers from the instance"
                " are visible. Extraction skipped."
            )
            return

        joined_layer_names = ", ".join(
            ["\"{}\"".format(name) for name in layer_names]
        )
        self.log.debug(
            "Instance has {} layers with names: {}".format(
                len(layer_names), joined_layer_names
            )
        )

        ignore_layers_transparency = instance.data.get(
            "ignoreLayersTransparency", False
        )

        # For the scene render subsets, an option has been added to override the ignore_layers_transparency
        # So a "render.scene" subset instance can allow transparency while the global value ignore transparency
        # for the other subsets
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

        make_playblast = instance.data["creator_attributes"].get("make_playblast", False)
        export_type = instance.data["creator_attributes"].get("export_type", "scene")
        is_review = instance.data["family"] == "review"

        # Prepare scene BG changes
        apply_background = instance.data["creator_attributes"].get(
            "apply_background", "No Operation"
        )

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

        # Change scene frame Start back to previous value
        execute_george("tv_startframe {}".format(scene_start_frame))

        # Sequence of one frame
        if not output_filepaths_by_frame_index:
            self.log.warning("Extractor did not create any output.")
            return

        # Frame start/end may be stored as float
        frame_start = int(instance.data["frameStart"])

        # Handles are not stored per instance but on Context
        handle_start = instance.context.data["handleStart"]

        # Prepare output frames
        output_frame_start = frame_start - handle_start

        # Change output frame start to 0 if handles cause it's negative number
        if output_frame_start < 0:
            self.log.warning((
                "Frame start with handles has negative value."
                " Changed to \"0\". Frames start: {}, Handle Start: {}"
            ).format(frame_start, handle_start))
            output_frame_start = 0

        # Calculate frame end
        output_frame_end = output_frame_start + (
            instance.context.data["sceneMarkOut"] - instance.context.data["sceneMarkIn"]
        )

        repre_files = self._rename_output_files(
            output_filepaths_by_frame_index,
            instance.data["calculatedMarkIn"],
            instance.data["calculatedMarkOut"],
            output_frame_start
        )

        # Fill tags and new families from project settings
        #instance_families = get_publish_instance_families(instance)
        tags = []
        custom_tags = []
        if "review" in instance.data["families"]:
            tags.append("review")

        # Retrieving review media type, default is video
        review_media_type = instance.data["creator_attributes"].get("review_media_type", None)
        if review_media_type is None:
            review_media_type = TVPaintReviewType(review_media_type)

        # Sequence of one frame
        single_file = len(repre_files) == 1
        if single_file:
            repre_files = repre_files[0]

        # if a custom_mark_range is given, always make the review a seq and not a video
        # It makes no sense to make a video of discontinuous frame range
        if review_media_type == TVPaintReviewType.Seq_Img.name and not single_file:
            if instance.data["ExportFramesWithoutOffset"]:
                custom_tags.append("extract_frames")
            else:
                custom_tags.append("extract_sequence")

        # Extension is hardcoded
        #   - changing extension would require change code
        new_repre = {
            "name": "png",
            "ext": "png",
            "files": repre_files,
            "stagingDir": instance.data["stagingDir"],
            "tags": tags,
            "custom_tags": custom_tags
        }

        if not single_file:
            if not instance.data["ExportFramesWithoutOffset"]:
                # We only want to add frame start information if it's a sequence without gap
                # Because if frameStart is present in the repr data an index remapping while occur
                # We don't want this in case of list of frames with gap(s)
                new_repre["frameStart"] = output_frame_start
            new_repre["frameEnd"] = output_frame_end

        self.log.debug("Creating new representation: {}".format(new_repre))

        instance.data["representations"].append(new_repre)
        instance.context.data["cleanupFullPaths"].append(instance.data["stagingDir"])

        if not thumbnail_fullpath:
            return

        thumbnail_ext = os.path.splitext(
            thumbnail_fullpath
        )[1].replace(".", "").lower()
        # Create thumbnail representation
        thumbnail_repre = {
            "name": "thumbnail",
            "ext": thumbnail_ext,
            "outputName": "thumb",
            "files": os.path.basename(thumbnail_fullpath),
            "stagingDir": instance.data["stagingDir"],
            "tags": ["thumbnail"]
        }
        instance.data["representations"].append(thumbnail_repre)

    def _rename_output_files(
        self, filepaths_by_frame, mark_in, mark_out, output_frame_start
    ):
        new_filepaths_by_frame = rename_filepaths_by_frame_start(
            filepaths_by_frame, mark_in, mark_out, output_frame_start
        )

        repre_filenames = []
        for filepath in new_filepaths_by_frame.values():
            repre_filenames.append(os.path.basename(filepath))

        if mark_in < output_frame_start:
            repre_filenames = list(reversed(repre_filenames))

        return repre_filenames
