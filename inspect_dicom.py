import pydicom

ds = pydicom.dcmread("data/e1a1bccc-20d29d26-a62f8ebd-75873338-70cb38b6/2205035686 NGUYEN DANG BAY 72T/25145808 CT he dong mach canh 128 day co tiem/CT CTA/CT000000.dcm")


fields = [
    "Modality",
    "BodyPartExamined",
    "StudyDescription",
    "SeriesDescription",
    "SeriesInstanceUID",
    "Rows",
    "Columns",
    "PixelSpacing",
    "SliceThickness",
    "SpacingBetweenSlices",
    "ImagePositionPatient",
    "ImageOrientationPatient",
    "InstanceNumber",
    "RescaleIntercept",
    "RescaleSlope",
    "BitsAllocated",
    "BitsStored",
]

for field in fields:
    print(f"{field}: {ds.get(field, 'N/A')}")