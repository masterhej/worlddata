/* SPDX-License-Identifier: MIT OR Apache-2.0 */
/*
 * WorldData C99 Foreign Function Interface (worlddata-capi)
 *
 * Panic-safe C ABI exposing the complete 224-channel WorldData catalog,
 * static vector map layers, unified global places directory, host/hardware
 * telemetry, scientific binary fixtures, and normalized live/demo snapshots.
 */

#ifndef WORLDDATA_CAPI_H
#define WORLDDATA_CAPI_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define WD_ABI_VERSION 1u

#define WD_OK  0
#define WD_ERR (-1)

/* Engine operating modes */
#define WD_MODE_DEMO 0u
#define WD_MODE_LIVE 1u

/* Channel source kinds (wd_channel_t::source_kind) */
#define WD_SOURCE_FEED      0u
#define WD_SOURCE_HYBRID    1u
#define WD_SOURCE_LOCAL     2u
#define WD_SOURCE_ARCHIVE   3u
#define WD_SOURCE_VISUAL    4u
#define WD_SOURCE_REFERENCE 5u

/* Channel editorial tiers (wd_channel_t::tier) */
#define WD_TIER_FLAGSHIP     0u
#define WD_TIER_STANDARD     1u
#define WD_TIER_ARCHIVE_DEEP 2u
#define WD_TIER_UTILITY      3u

/* Catalog search facets */
#define WD_FACET_ALL     0u
#define WD_FACET_LIVE    1u
#define WD_FACET_LOCAL   2u
#define WD_FACET_ARCHIVE 3u
#define WD_FACET_MAPPED  4u
#define WD_FACET_VISUAL  5u

/* Catalog ordering modes */
#define WD_SORT_LOGICAL      0u
#define WD_SORT_BY_DOMAIN    1u
#define WD_SORT_ALPHABETICAL 2u

/* Vector map layers (wd_map_layer_get) */
#define WD_MAP_LAYER_COASTLINES 0u
#define WD_MAP_LAYER_BORDERS    1u
#define WD_MAP_LAYER_PLATES     2u

/* Normalized snapshot presentation archetypes (wd_snapshot_meta_t::archetype) */
#define WD_ARCHETYPE_GLOBE_GEO      0u
#define WD_ARCHETYPE_TIME_SERIES    1u
#define WD_ARCHETYPE_TERRAIN_3D     2u
#define WD_ARCHETYPE_SPECTROGRAM    3u
#define WD_ARCHETYPE_POLAR_DUAL     4u
#define WD_ARCHETYPE_SCATTER_ASTRO  5u
#define WD_ARCHETYPE_MARKET_FINANCE 6u
#define WD_ARCHETYPE_OPS_TELEMETRY  7u
#define WD_ARCHETYPE_WORLD_ATLAS    8u

typedef struct wd_engine_t wd_engine_t;
typedef struct wd_snapshot_t wd_snapshot_t;

typedef void (*wd_wake_fn)(void* user);

/* =========================================================================
 * 1. Engine Lifecycle & Async Live/Demo Polling
 * ========================================================================= */

typedef struct wd_config_t {
    uint32_t mode;
    uint64_t seed;
    uint64_t demo_epoch_unix;
    uint8_t commercial_only;
    wd_wake_fn on_wake;
    void* on_wake_user;
} wd_config_t;

uint32_t wd_abi_version(void);
wd_engine_t* wd_engine_create(const wd_config_t* cfg);
void wd_engine_destroy(wd_engine_t* engine);
void wd_engine_set_mode(wd_engine_t* engine, uint32_t mode);
uint32_t wd_engine_mode(const wd_engine_t* engine);
void wd_engine_set_commercial_only(wd_engine_t* engine, uint8_t commercial_only);
uint8_t wd_engine_commercial_only(const wd_engine_t* engine);
void wd_engine_subscribe(wd_engine_t* engine, const char* channel_key, int32_t place_index);
void wd_engine_unsubscribe_all(wd_engine_t* engine);
void wd_engine_request_poll(wd_engine_t* engine, const char* channel_key);
uint32_t wd_engine_poll_dirty(wd_engine_t* engine, uint32_t* out_indices, uint32_t cap);

/* =========================================================================
 * 2. Static Zero-Copy Catalog (7 domains, 15 topics, 70 collections,
 *    43 providers, 224 channels)
 * ========================================================================= */

typedef struct wd_domain_t {
    const char* id;
    const char* label;
    const char* short_name;
    uint16_t order;
    const char* description;
} wd_domain_t;

typedef struct wd_topic_t {
    const char* id;
    const char* label;
    const char* domain;
    uint32_t domain_index;
    uint16_t order;
} wd_topic_t;

typedef struct wd_collection_t {
    const char* id;
    const char* label;
    const char* parents_csv;
    const char* lead;
    uint16_t order;
    const char* aliases;
} wd_collection_t;

typedef struct wd_provider_t {
    const char* id;
    const char* name;
    const char* url;
    const char* license;
    const char* attribution;
    uint8_t commercial_ok;
    const char* commercial_tier;
    const char* commercial_note;
} wd_provider_t;

typedef struct wd_channel_t {
    const char* key;
    const char* title;
    const char* short_name;
    const char* domain;
    uint32_t domain_index;
    const char* primary_collection;
    const char* collections_csv;
    uint32_t source_kind;
    const char* source_badge;
    uint32_t tier;
    uint16_t rank;
    uint8_t mapped;
    uint8_t requires_key;
    uint8_t commercial_ok;
    const char* provider_id;
    const char* provider_name;
    const char* provider_license;
    const char* provider_url;
    const char* provider_attribution;
    const char* aliases;
    const char* description;
    const char* measurement_note;
    const char* reference_period;
    const char* source_edition;
    const char* atlas_ids_csv;
} wd_channel_t;

uint32_t wd_domain_count(void);
int32_t wd_domain_get(uint32_t idx, wd_domain_t* out);

uint32_t wd_topic_count(void);
int32_t wd_topic_get(uint32_t idx, wd_topic_t* out);

uint32_t wd_collection_count(void);
int32_t wd_collection_get(uint32_t idx, wd_collection_t* out);

uint32_t wd_provider_count(void);
int32_t wd_provider_get(uint32_t idx, wd_provider_t* out);

uint32_t wd_channel_count(void);
int32_t wd_channel_get(uint32_t idx, wd_channel_t* out);
int32_t wd_channel_find(const char* key);
uint32_t wd_channel_search(
    const char* query,
    uint32_t facet,
    uint32_t sort_mode,
    uint32_t* out_indices,
    uint32_t cap);
uint32_t wd_channel_search_ex(
    const char* query,
    uint32_t facet,
    uint32_t sort_mode,
    uint8_t commercial_only,
    uint32_t* out_indices,
    uint32_t cap);

/* =========================================================================
 * 3. Static Vector Map Layers & Countries
 * ========================================================================= */

typedef struct wd_geo_pt_t {
    float lat;
    float lon;
} wd_geo_pt_t;

typedef struct wd_country_t {
    const char* code;
    const char* name;
    float lat;
    float lon;
} wd_country_t;

/*
 * CSR polyline layout: out_poly_offsets points to (out_poly_count + 1) uint32_t
 * values where polyline i spans out_pts[offsets[i] .. offsets[i + 1]].
 */
int32_t wd_map_layer_get(
    uint32_t layer_id,
    const wd_geo_pt_t** out_pts,
    uint32_t* out_pt_count,
    const uint32_t** out_poly_offsets,
    uint32_t* out_poly_count);

uint32_t wd_country_count(void);
int32_t wd_country_get(uint32_t idx, wd_country_t* out);

/* =========================================================================
 * 4. Unified Places Directory & Haversine Nearby Search
 * ========================================================================= */

typedef struct wd_place_t {
    const char* id;
    const char* name;
    const char* region;
    const char* channel_key;
    const char* detail;
    const char* url;
    double lat;
    double lon;
    uint8_t has_coords;
    int32_t channel_place_index;
} wd_place_t;

uint32_t wd_place_count(void);
int32_t wd_place_get(uint32_t idx, wd_place_t* out);
uint32_t wd_place_search(
    const char* channel_key_or_null,
    const char* query,
    uint32_t* out_indices,
    uint32_t cap);
uint32_t wd_place_nearby(
    double lat,
    double lon,
    double max_km,
    const char* channel_key_or_null,
    uint32_t* out_indices,
    double* out_dist_km,
    uint32_t cap);

/* =========================================================================
 * 5. Real Host & Hardware Telemetry
 * ========================================================================= */

typedef struct wd_host_metrics_t {
    float cpu_pct;
    uint32_t core_count;
    float core_pct[64];
    double mem_used_mb;
    double mem_total_mb;
    double swap_used_mb;
    double swap_total_mb;
    float gpu_load_pct;
    float gpu_vram_pct;
    float gpu_power_w;
    float gpu_temp_c;
    double net_rx_kbs;
    double net_tx_kbs;
    double disk_read_mbs;
    double disk_write_mbs;
    float load1;
    float load5;
    float load15;
    uint32_t process_count;
    char hostname[64];
    char gpu_name[64];
} wd_host_metrics_t;

int32_t wd_host_metrics_get(wd_engine_t* engine, uint64_t tick, wd_host_metrics_t* out);

/* =========================================================================
 * 6. Flagship Scientific Binary Fixtures (MOLA, Saturn UVIS, 2D Grids)
 * ========================================================================= */

typedef struct wd_mola_landmark_t {
    const char* name;
    uint16_t row;
    uint16_t col;
    int16_t elev_m;
    float lat;
    float lon;
} wd_mola_landmark_t;

typedef struct wd_mola_view_t {
    const char* id;
    const char* name;
    const char* subtitle;
    uint32_t rows;
    uint32_t cols;
    int16_t min_m;
    int16_t max_m;
    const int16_t* metres;
    const uint16_t* observations;
    uint32_t landmark_count;
    wd_mola_landmark_t landmarks[8];
} wd_mola_view_t;

typedef struct wd_saturn_sample_t {
    int64_t tdb_us;
    uint32_t radius_m;
    uint32_t solar_diam_m;
    int32_t transparency_milli;
    int32_t tau_e5;
} wd_saturn_sample_t;

typedef struct wd_saturn_view_t {
    uint32_t count;
    uint32_t inner_m;
    uint32_t outer_m;
    const wd_saturn_sample_t* samples;
} wd_saturn_view_t;

typedef struct wd_grid_view_t {
    const char* title;
    const char* unit;
    uint32_t rows;
    uint32_t cols;
    float min_val;
    float max_val;
    const float* values;
} wd_grid_view_t;

uint32_t wd_mola_site_count(void);
int32_t wd_mola_get(uint32_t site_idx, wd_mola_view_t* out);
int32_t wd_saturn_uvis_get(wd_saturn_view_t* out);
int32_t wd_grid_fixture_get(const char* channel_key, int32_t place_idx, wd_grid_view_t* out);

/* =========================================================================
 * 7. Universal 224-Channel Normalized Snapshot API
 * ========================================================================= */

typedef struct wd_snapshot_meta_t {
    const char* channel_key;
    const char* source_label;
    const char* status_badge;
    const char* error_msg;
    uint64_t observed_unix;
    uint32_t archetype;
    const char* shape;
    uint32_t line_count;
    uint32_t marker_count;
    uint32_t series_count;
    uint32_t grid_rows;
    uint32_t grid_cols;
    float grid_min;
    float grid_max;
    const float* grid_vals;
} wd_snapshot_meta_t;

typedef struct wd_geo_marker_t {
    float lat;
    float lon;
    float alt_km;
    float value;
    uint32_t category;
    char label[64];
} wd_geo_marker_t;

typedef struct wd_series_view_t {
    const char* name;
    const char* unit;
    uint32_t count;
    const double* x;
    const double* y;
    double min_y;
    double max_y;
    double latest_y;
} wd_series_view_t;

wd_snapshot_t* wd_channel_snapshot_acquire(
    wd_engine_t* engine,
    const char* channel_key,
    int32_t place_idx,
    uint64_t tick);
void wd_snapshot_release(wd_snapshot_t* snap);
int32_t wd_snapshot_meta(const wd_snapshot_t* snap, wd_snapshot_meta_t* out);
const char* wd_snapshot_line(const wd_snapshot_t* snap, uint32_t idx);
int32_t wd_snapshot_marker(const wd_snapshot_t* snap, uint32_t idx, wd_geo_marker_t* out);
int32_t wd_snapshot_series(const wd_snapshot_t* snap, uint32_t idx, wd_series_view_t* out);

#ifdef __cplusplus
}
#endif

#endif /* WORLDDATA_CAPI_H */
