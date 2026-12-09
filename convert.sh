#!/bin/bash

# Set the FreeSurfer environment here, after Singularity handles its environment: the image's
# own PATH and FREESURFER_HOME are not always applied under `singularity exec -e`.
export FREESURFER_HOME=/usr/local/freesurfer
export PATH=/freesurfer-bin:$PATH

fsdir=$(jq -r .output config.json)

mri_convert $fsdir/mri/aparc+aseg.mgz secondary/aparc+aseg.nii.gz
mri_convert $fsdir/mri/aparc.a2009s+aseg.mgz secondary/aparc.a2009s+aseg.nii.gz
if [ -f $fsdir/mri/aparc.DKTatlas+aseg.mgz ]; then
    mri_convert $fsdir/mri/aparc.DKTatlas+aseg.mgz secondary/aparc.DKTatlas+aseg.nii.gz
fi
