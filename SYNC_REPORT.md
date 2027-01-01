# Audio/Video Sync Report

**Date:** 2026-12-31  
**Media Player Used:** VLC (confirmed by user)  
**Audio Output Device:** Not specified by user (laptop speakers or wired headphones requested)

---

## Status Lines (App / Analysis)

### 10-Minute Recording (`C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_174828.mkv`)
- **Pacing (`analysis.describe` at 60 fps):** `stuttering: 37.3 fps, 70% on time, jitter 28.6 ms, worst gap 734 ms, missing 13617 | 1.3 GB/hour`
- **UI Line 1 / Capture Method:** Not pasted by user (file encoded with `libx264` `yuv444p` + `aac` mix + `flac` system + `flac` mic)

### 60-Second Sync Test Recording (`C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_184609.mkv`)
- **Pacing (`analysis.describe` at 60 fps):** `slight stutter: 57.8 fps, 97% on time, jitter 4.5 ms, worst gap 217 ms, missing 144 | 0.5 GB/hour`
- **UI Line 1 / Capture Method:** Not pasted by user (file encoded with `h264_qsv` `yuv420p` + `aac` System audio + `flac` System audio original)

---

## 1. 10-Minute Recording (`rec_20261231_174828.mkv`)

### `python tests/sync_check.py check "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_174828.mkv"`
```text
[
 {
  "index": 0,
  "codec_name": "h264",
  "codec_type": "video",
  "start_time": "0.000000",
  "tags": {}
 },
 {
  "index": 1,
  "codec_name": "aac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "Mix (System + cleaned Microphone)"
  }
 },
 {
  "index": 2,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio (original)"
  }
 },
 {
  "index": 3,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "Microphone (original)"
  }
 }
]
video: 0.000 to 600.617 s
audio 0: -0.021 to 600.619 s, ends +0.002 s from video
  offsets (time s, ms; + means sound is late): no flash/beep pairs
audio 1: 0.000 to 600.607 s, ends -0.010 s from video
  offsets (time s, ms; + means sound is late): no flash/beep pairs
audio 2: 0.000 to 600.614 s, ends -0.003 s from video
  offsets (time s, ms; + means sound is late): no flash/beep pairs
```

### `ffprobe -show_streams -show_format -of json "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_174828.mkv"`
```json
{
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
            "profile": "High 4:4:4 Predictive",
            "level": 42,
            "codec_type": "video",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "avc1.f4002a",
            "width": 1600,
            "height": 900,
            "coded_width": 1600,
            "coded_height": 900,
            "has_b_frames": 2,
            "sample_aspect_ratio": "1:1",
            "display_aspect_ratio": "16:9",
            "pix_fmt": "yuv444p",
            "color_range": "tv",
            "color_space": "bt709",
            "color_transfer": "bt709",
            "color_primaries": "bt709",
            "chroma_location": "left",
            "field_order": "progressive",
            "is_avc": "true",
            "nal_length_size": "4",
            "r_frame_rate": "60/1",
            "avg_frame_rate": "60/1",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "8",
            "extradata_size": 53,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "ENCODER": "Lavc63.24.100 libx264",
                "DURATION": "00:10:00.634000000"
            }
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_long_name": "AAC (Advanced Audio Coding)",
            "profile": "LC",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "mp4a.40.2",
            "sample_fmt": "fltp",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 1024,
            "seek_preroll": 1024,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "extradata_size": 5,
            "disposition": {
                "default": 1,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "Mix (System + cleaned Microphone)",
                "ENCODER": "Lavc63.24.100 aac",
                "DURATION": "00:10:00.655000000"
            }
        },
        {
            "index": 2,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:10:00.634000000"
            }
        },
        {
            "index": 3,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "Microphone (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:10:00.634000000"
            }
        }
    ],
    "format": {
        "filename": "C:\\Users\\Windows 11-Pro\\Videos\\Recordings\\rec_20261231_174828.mkv",
        "nb_streams": 4,
        "nb_programs": 0,
        "nb_stream_groups": 0,
        "format_name": "matroska,webm",
        "format_long_name": "Matroska / WebM",
        "start_time": "0.000000",
        "duration": "600.655000",
        "size": "210866484",
        "bit_rate": "2808487",
        "probe_score": 100,
        "tags": {
            "ENCODER": "Lavf63.16.100"
        }
    }
}
```

---

## 2. 60-Second Sync Test Recording (`rec_20261231_184609.mkv`)

### `python tests/sync_check.py check "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_184609.mkv"`
```text
[
 {
  "index": 0,
  "codec_name": "h264",
  "codec_type": "video",
  "start_time": "0.000000",
  "tags": {}
 },
 {
  "index": 1,
  "codec_name": "aac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio"
  }
 },
 {
  "index": 2,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio (original)"
  }
 }
]
video: 0.000 to 66.117 s
audio 0: -0.021 to 66.133 s, ends +0.016 s from video
  offsets (time s, ms; + means sound is late): [(10.4, -151), (15.4, -146), (20.4, -173), (25.4, -158), (30.4, -167), (35.4, -192), (40.4, -186), (45.4, -195), (50.4, -261), (55.4, -272), (60.4, -299)]
audio 1: 0.000 to 66.133 s, ends +0.016 s from video
  offsets (time s, ms; + means sound is late): [(10.4, -156), (15.4, -151), (20.4, -178), (25.4, -163), (30.4, -172), (35.4, -197), (40.4, -191), (45.4, -200), (50.4, -266), (55.4, -277), (60.4, -304)]
```

### `ffprobe -show_streams -show_format -of json "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_184609.mkv"`
```json
{
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
            "profile": "High",
            "level": 42,
            "codec_type": "video",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "avc1.64002a",
            "width": 1600,
            "height": 900,
            "coded_width": 1600,
            "coded_height": 900,
            "has_b_frames": 1,
            "sample_aspect_ratio": "1:1",
            "display_aspect_ratio": "16:9",
            "pix_fmt": "yuv420p",
            "color_range": "tv",
            "color_space": "bt709",
            "color_transfer": "bt709",
            "color_primaries": "bt709",
            "chroma_location": "left",
            "field_order": "progressive",
            "is_avc": "true",
            "nal_length_size": "4",
            "r_frame_rate": "60/1",
            "avg_frame_rate": "60/1",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "8",
            "extradata_size": 49,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "ENCODER": "Lavc63.24.100 h264_qsv",
                "DURATION": "00:01:06.134000000"
            }
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_long_name": "AAC (Advanced Audio Coding)",
            "profile": "LC",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "mp4a.40.2",
            "sample_fmt": "fltp",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 1024,
            "seek_preroll": 1024,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "extradata_size": 5,
            "disposition": {
                "default": 1,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio",
                "ENCODER": "Lavc63.24.100 aac",
                "DURATION": "00:01:06.155000000"
            }
        },
        {
            "index": 2,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:01:06.134000000"
            }
        }
    ],
    "format": {
        "filename": "C:\\Users\\Windows 11-Pro\\Videos\\Recordings\\rec_20261231_184609.mkv",
        "nb_streams": 3,
        "nb_programs": 0,
        "nb_stream_groups": 0,
        "format_name": "matroska,webm",
        "format_long_name": "Matroska / WebM",
        "start_time": "0.000000",
        "duration": "66.155000",
        "size": "8734031",
        "bit_rate": "1056189",
        "probe_score": 100,
        "tags": {
            "ENCODER": "Lavf63.16.100"
        }
    }
}
```

---

## 3. New 60-Second Sync Test Recording (`rec_20261231_185253.mkv`)

- **Pacing (`analysis.describe` at 60 fps):** `slight stutter: 58.1 fps, 97% on time, jitter 3.9 ms, worst gap 167 ms, missing 135 | 0.5 GB/hour`

### `python tests/sync_check.py check "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_185253.mkv"`
```text
[
 {
  "index": 0,
  "codec_name": "h264",
  "codec_type": "video",
  "start_time": "0.000000",
  "tags": {}
 },
 {
  "index": 1,
  "codec_name": "aac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio"
  }
 },
 {
  "index": 2,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio (original)"
  }
 }
]
video: 0.000 to 68.750 s
audio 0: -0.021 to 68.757 s, ends +0.007 s from video
  offsets (time s, ms; + means sound is late): [(6.1, -130), (11.0, -63), (16.0, -63), (21.0, -46), (26.0, -70), (31.0, -60), (36.0, -101), (41.0, -85), (46.0, -75), (51.0, -108), (56.0, -75), (61.0, -92), (66.9, 1850)]
audio 1: 0.000 to 68.741 s, ends -0.009 s from video
  offsets (time s, ms; + means sound is late): [(6.1, -135), (11.0, -68), (16.0, -68), (21.0, -51), (26.0, -75), (31.0, -65), (36.0, -106), (41.0, -90), (46.0, -80), (51.0, -113), (56.0, -80), (61.0, -97), (66.9, 1850)]
```

### `ffprobe -show_streams -show_format -of json "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_185253.mkv"`
```json
{
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
            "profile": "High",
            "level": 42,
            "codec_type": "video",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "avc1.64002a",
            "width": 1600,
            "height": 900,
            "coded_width": 1600,
            "coded_height": 900,
            "has_b_frames": 1,
            "sample_aspect_ratio": "1:1",
            "display_aspect_ratio": "16:9",
            "pix_fmt": "yuv420p",
            "color_range": "tv",
            "color_space": "bt709",
            "color_transfer": "bt709",
            "color_primaries": "bt709",
            "chroma_location": "left",
            "field_order": "progressive",
            "is_avc": "true",
            "nal_length_size": "4",
            "r_frame_rate": "60/1",
            "avg_frame_rate": "60/1",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "8",
            "extradata_size": 49,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "ENCODER": "Lavc63.24.100 h264_qsv",
                "DURATION": "00:01:08.767000000"
            }
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_long_name": "AAC (Advanced Audio Coding)",
            "profile": "LC",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "mp4a.40.2",
            "sample_fmt": "fltp",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 1024,
            "seek_preroll": 1024,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "extradata_size": 5,
            "disposition": {
                "default": 1,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio",
                "ENCODER": "Lavc63.24.100 aac",
                "DURATION": "00:01:08.788000000"
            }
        },
        {
            "index": 2,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:01:08.767000000"
            }
        }
    ],
    "format": {
        "filename": "C:\\Users\\Windows 11-Pro\\Videos\\Recordings\\rec_20261231_185253.mkv",
        "nb_streams": 3,
        "nb_programs": 0,
        "nb_stream_groups": 0,
        "format_name": "matroska,webm",
        "format_long_name": "Matroska / WebM",
        "start_time": "0.000000",
        "duration": "68.788000",
        "size": "9612117",
        "bit_rate": "1117883",
        "probe_score": 100,
        "tags": {
            "ENCODER": "Lavf63.16.100"
        }
    }
}
```

---

## 4. New 60-Second Sync Test Recording (`rec_20261231_185945.mkv`)

- **Pacing (`analysis.describe` at 60 fps):** `stuttering: 54.5 fps, 91% on time, jitter 5.5 ms, worst gap 83 ms, missing 334 | 0.5 GB/hour`

### `python tests/sync_check.py check "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_185945.mkv"`
```text
[
 {
  "index": 0,
  "codec_name": "h264",
  "codec_type": "video",
  "start_time": "0.000000",
  "tags": {}
 },
 {
  "index": 1,
  "codec_name": "aac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio"
  }
 },
 {
  "index": 2,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio (original)"
  }
 }
]
video: 0.000 to 60.933 s
audio 0: -0.021 to 60.949 s, ends +0.016 s from video
  offsets (time s, ms; + means sound is late): [(5.3, -67), (10.2, -50), (15.3, -67), (20.3, -67), (25.2, -57), (30.2, -57), (35.3, -74), (40.2, -65), (45.3, -82), (50.3, -82), (55.2, -65)]
audio 1: 0.000 to 60.941 s, ends +0.008 s from video
  offsets (time s, ms; + means sound is late): [(5.3, -72), (10.2, -55), (15.3, -72), (20.3, -72), (25.2, -62), (30.2, -62), (35.3, -79), (40.2, -70), (45.3, -87), (50.3, -87), (55.2, -70)]
```

### `ffprobe -show_streams -show_format -of json "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_185945.mkv"`
```json
{
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
            "profile": "High 4:4:4 Predictive",
            "level": 42,
            "codec_type": "video",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "avc1.f4002a",
            "width": 1600,
            "height": 900,
            "coded_width": 1600,
            "coded_height": 900,
            "has_b_frames": 0,
            "sample_aspect_ratio": "1:1",
            "display_aspect_ratio": "16:9",
            "pix_fmt": "gbrp",
            "color_range": "pc",
            "color_space": "gbr",
            "color_transfer": "iec61966-2-1",
            "color_primaries": "bt709",
            "chroma_location": "left",
            "field_order": "progressive",
            "is_avc": "true",
            "nal_length_size": "4",
            "r_frame_rate": "60/1",
            "avg_frame_rate": "60/1",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "8",
            "extradata_size": 49,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "ENCODER": "Lavc63.24.100 libx264rgb",
                "DURATION": "00:01:00.950000000"
            }
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_long_name": "AAC (Advanced Audio Coding)",
            "profile": "LC",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "mp4a.40.2",
            "sample_fmt": "fltp",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 1024,
            "seek_preroll": 1024,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "extradata_size": 5,
            "disposition": {
                "default": 1,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio",
                "ENCODER": "Lavc63.24.100 aac",
                "DURATION": "00:01:00.971000000"
            }
        },
        {
            "index": 2,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:01:00.950000000"
            }
        }
    ],
    "format": {
        "filename": "C:\\Users\\Windows 11-Pro\\Videos\\Recordings\\rec_20261231_185945.mkv",
        "nb_streams": 3,
        "nb_programs": 0,
        "nb_stream_groups": 0,
        "format_name": "matroska,webm",
        "format_long_name": "Matroska / WebM",
        "start_time": "0.000000",
        "duration": "60.971000",
        "size": "8159026",
        "bit_rate": "1070545",
        "probe_score": 100,
        "tags": {
            "ENCODER": "Lavf63.16.100"
        }
    }
}
```

---

## 5. New 60-Second Sync Test Recording (`rec_20261231_192214.mkv`)

- **Pacing (`analysis.describe` at 30 fps):** `smooth: 29.8 fps, 100% on time, jitter 6.2 ms, worst gap 300 ms, missing 10 | 0.5 GB/hour`

### `python tests/sync_check.py check "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_192214.mkv"`
```text
[
 {
  "index": 0,
  "codec_name": "h264",
  "codec_type": "video",
  "start_time": "0.000000",
  "tags": {}
 },
 {
  "index": 1,
  "codec_name": "aac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio"
  }
 },
 {
  "index": 2,
  "codec_name": "flac",
  "codec_type": "audio",
  "start_time": "0.000000",
  "tags": {
   "title": "System audio (original)"
  }
 }
]
video: 0.000 to 64.233 s
audio 0: -0.021 to 64.256 s, ends +0.023 s from video
  offsets (time s, ms; + means sound is late): [(12.6, -2), (17.6, -2), (22.6, -2), (27.6, -2), (32.6, -2), (37.6, -2), (42.6, -2), (47.7, -36), (52.6, -2), (57.6, -2), (62.6, -17)]
audio 1: 0.000 to 64.219 s, ends -0.014 s from video
  offsets (time s, ms; + means sound is late): [(12.6, -7), (17.6, -7), (22.6, -7), (32.6, -7), (37.6, -7), (42.6, -7), (47.7, -41), (52.6, -7), (57.6, -7), (62.6, -22)]
```

### `ffprobe -show_streams -show_format -of json "C:\Users\Windows 11-Pro\Videos\Recordings\rec_20261231_192214.mkv"`
```json
{
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
            "profile": "High",
            "level": 40,
            "codec_type": "video",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "avc1.640028",
            "width": 1600,
            "height": 900,
            "coded_width": 1600,
            "coded_height": 900,
            "has_b_frames": 1,
            "sample_aspect_ratio": "1:1",
            "display_aspect_ratio": "16:9",
            "pix_fmt": "yuv420p",
            "color_range": "tv",
            "color_space": "bt709",
            "color_transfer": "bt709",
            "color_primaries": "bt709",
            "chroma_location": "left",
            "field_order": "progressive",
            "is_avc": "true",
            "nal_length_size": "4",
            "r_frame_rate": "30/1",
            "avg_frame_rate": "30/1",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "8",
            "extradata_size": 49,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "ENCODER": "Lavc63.24.100 h264_qsv",
                "DURATION": "00:01:04.266000000"
            }
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_long_name": "AAC (Advanced Audio Coding)",
            "profile": "LC",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "mp4a.40.2",
            "sample_fmt": "fltp",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 1024,
            "seek_preroll": 1024,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "extradata_size": 5,
            "disposition": {
                "default": 1,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio",
                "ENCODER": "Lavc63.24.100 aac",
                "DURATION": "00:01:04.287000000"
            }
        },
        {
            "index": 2,
            "codec_name": "flac",
            "codec_long_name": "FLAC (Free Lossless Audio Codec)",
            "codec_type": "audio",
            "codec_tag_string": "[0][0][0][0]",
            "codec_tag": "0x0000",
            "mime_codec_string": "flac",
            "sample_fmt": "s32",
            "sample_rate": "48000",
            "channels": 2,
            "channel_layout": "stereo",
            "bits_per_sample": 0,
            "initial_padding": 0,
            "seek_preroll": 0,
            "r_frame_rate": "0/0",
            "avg_frame_rate": "0/0",
            "time_base": "1/1000",
            "start_pts": 0,
            "start_time": "0.000000",
            "bits_per_raw_sample": "24",
            "extradata_size": 34,
            "disposition": {
                "default": 0,
                "dub": 0,
                "original": 0,
                "comment": 0,
                "lyrics": 0,
                "karaoke": 0,
                "forced": 0,
                "hearing_impaired": 0,
                "visual_impaired": 0,
                "clean_effects": 0,
                "attached_pic": 0,
                "timed_thumbnails": 0,
                "non_diegetic": 0,
                "captions": 0,
                "descriptions": 0,
                "metadata": 0,
                "dependent": 0,
                "still_image": 0,
                "multilayer": 0
            },
            "tags": {
                "title": "System audio (original)",
                "ENCODER": "Lavc63.24.100 flac",
                "DURATION": "00:01:04.266000000"
            }
        }
    ],
    "format": {
        "filename": "C:\\Users\\Windows 11-Pro\\Videos\\Recordings\\rec_20261231_192214.mkv",
        "nb_streams": 3,
        "nb_programs": 0,
        "nb_stream_groups": 0,
        "format_name": "matroska,webm",
        "format_long_name": "Matroska / WebM",
        "start_time": "0.000000",
        "duration": "64.287000",
        "size": "8062373",
        "bit_rate": "1003297",
        "probe_score": 100,
        "tags": {
            "ENCODER": "Lavf63.16.100"
        }
    }
}
```
