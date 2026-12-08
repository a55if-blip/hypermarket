//! Pure Rust partner property layer, geo projection, and dashboard aggregation.
//!
//! Fixed-size `Copy` structs, zero heap allocation, no `unsafe`, no `unwrap`,
//! and no invented prices or locations (`None` when not listed).

use crate::error::OrganismError;

/// Operational status of a partner property on the spatial layer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[repr(u8)]
pub enum PartnerStatus {
    #[default]
    Active = 0,
    Paused = 1,
    Unverified = 2,
}

impl PartnerStatus {
    #[must_use]
    pub const fn from_code(code: u8) -> Self {
        match code {
            0 => Self::Active,
            1 => Self::Paused,
            _ => Self::Unverified,
        }
    }
}

/// Fixed-size partner property record (no heap allocation).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PartnerProperty {
    pub id: u32,
    pub atoll_code: [u8; 16],
    pub atoll_len: u8,
    pub lat: f64,
    pub lon: f64,
    pub listed_offers: u32,
    pub unlisted_offers: u32,
    pub avg_listed_mvr: Option<f64>,
    pub status: PartnerStatus,
}

impl PartnerProperty {
    /// Creates a `PartnerProperty`, sanitizing non-finite `avg_listed_mvr` to `None`.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        id: u32,
        atoll_code: &str,
        lat: f64,
        lon: f64,
        listed_offers: u32,
        unlisted_offers: u32,
        avg_listed_mvr: Option<f64>,
        status: PartnerStatus,
    ) -> Result<Self, OrganismError> {
        if !lat.is_finite() || !lon.is_finite() {
            return Err(OrganismError::NonFiniteInput);
        }
        let mut buf = [0u8; 16];
        let bytes = atoll_code.trim().as_bytes();
        let len = bytes.len().min(16);
        buf[..len].copy_from_slice(&bytes[..len]);

        let clean_avg = match avg_listed_mvr {
            Some(v) if v.is_finite() && v >= 0.0 && listed_offers > 0 => Some(v),
            _ => None,
        };

        Ok(Self {
            id,
            atoll_code: buf,
            atoll_len: len as u8,
            lat,
            lon,
            listed_offers,
            unlisted_offers,
            avg_listed_mvr: clean_avg,
            status,
        })
    }

    /// Returns true if this property's atoll code matches `query` (case-insensitive ASCII).
    #[must_use]
    pub fn matches_atoll(&self, query: &str) -> bool {
        let q = query.trim();
        if q.is_empty() {
            return true;
        }
        let stored = &self.atoll_code[..usize::from(self.atoll_len).min(16)];
        stored.eq_ignore_ascii_case(q.as_bytes())
    }
}

/// Aggregated metrics shown on the partner dashboard.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct PartnerDashboardSummary {
    pub total_properties: u32,
    pub active_properties: u32,
    pub selected_atoll_properties: u32,
    pub total_listed_offers: u32,
    pub total_unlisted_offers: u32,
    pub mean_listed_mvr: Option<f64>,
}

/// Aggregates partner dashboard metrics without inventing missing prices.
#[must_use]
pub fn summarize_partner_dashboard(
    properties: &[PartnerProperty],
    selected_atoll_code: &str,
) -> PartnerDashboardSummary {
    let mut summary = PartnerDashboardSummary::default();
    let mut price_sum = 0.0;
    let mut price_weight = 0u64;

    for prop in properties {
        summary.total_properties = summary.total_properties.saturating_add(1);
        if prop.status == PartnerStatus::Active {
            summary.active_properties = summary.active_properties.saturating_add(1);
        }
        if prop.matches_atoll(selected_atoll_code) {
            summary.selected_atoll_properties = summary.selected_atoll_properties.saturating_add(1);
            summary.total_listed_offers = summary
                .total_listed_offers
                .saturating_add(prop.listed_offers);
            summary.total_unlisted_offers = summary
                .total_unlisted_offers
                .saturating_add(prop.unlisted_offers);
            if let Some(avg) = prop.avg_listed_mvr
                && avg.is_finite()
                && prop.listed_offers > 0
            {
                let w = u64::from(prop.listed_offers);
                price_sum += avg * (w as f64);
                price_weight = price_weight.saturating_add(w);
            }
        }
    }

    if price_weight > 0 {
        let mean = price_sum / (price_weight as f64);
        if mean.is_finite() {
            summary.mean_listed_mvr = Some(mean);
        }
    }

    summary
}

/// Projects `(lon, lat)` into SVG viewport `(x, y)` coordinates with uniform aspect scaling.
#[allow(clippy::too_many_arguments)]
pub fn project_lon_lat(
    lon: f64,
    lat: f64,
    min_lon: f64,
    max_lon: f64,
    min_lat: f64,
    max_lat: f64,
    width: f64,
    height: f64,
    padding: f64,
) -> Result<(f64, f64), OrganismError> {
    if !lon.is_finite()
        || !lat.is_finite()
        || !min_lon.is_finite()
        || !max_lon.is_finite()
        || !min_lat.is_finite()
        || !max_lat.is_finite()
        || !width.is_finite()
        || !height.is_finite()
        || !padding.is_finite()
    {
        return Err(OrganismError::NonFiniteInput);
    }
    if width <= 0.0 || height <= 0.0 {
        return Err(OrganismError::InvalidViewport);
    }
    if max_lon <= min_lon || max_lat <= min_lat {
        return Err(OrganismError::InvalidBounds);
    }

    let pad = padding.max(0.0).min(width.min(height) * 0.25);
    let draw_w = (width - pad * 2.0).max(1.0);
    let draw_h = (height - pad * 2.0).max(1.0);
    let scale = (draw_w / (max_lon - min_lon)).min(draw_h / (max_lat - min_lat));
    let offset_x = pad + (draw_w - (max_lon - min_lon) * scale) * 0.5;
    let offset_y = pad + (draw_h - (max_lat - min_lat) * scale) * 0.5;

    let x = offset_x + (lon - min_lon) * scale;
    let y = offset_y + (max_lat - lat) * scale;
    Ok((x, y))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn partner_dashboard_aggregates_honestly_without_inventing_prices() {
        let p1 = PartnerProperty::new(
            1,
            "K",
            3.94,
            73.49,
            4,
            2,
            Some(1500.0),
            PartnerStatus::Active,
        )
        .expect("valid");
        let p2 = PartnerProperty::new(2, "AA", 4.26, 72.99, 0, 3, None, PartnerStatus::Paused)
            .expect("valid");
        let props = [p1, p2];

        let all = summarize_partner_dashboard(&props, "");
        assert_eq!(all.total_properties, 2);
        assert_eq!(all.active_properties, 1);
        assert_eq!(all.total_listed_offers, 4);
        assert_eq!(all.total_unlisted_offers, 5);
        assert_eq!(all.mean_listed_mvr, Some(1500.0));

        let aa = summarize_partner_dashboard(&props, "aa");
        assert_eq!(aa.selected_atoll_properties, 1);
        assert_eq!(aa.mean_listed_mvr, None);
    }

    #[test]
    fn project_lon_lat_returns_finite_coords_and_rejects_bad_bounds() {
        let pt = project_lon_lat(73.5, 4.17, 72.6, 73.8, 3.2, 5.0, 600.0, 400.0, 24.0)
            .expect("valid projection");
        assert!(pt.0.is_finite() && pt.1.is_finite());
        assert!((24.0..=576.0).contains(&pt.0));
        assert!((24.0..=376.0).contains(&pt.1));

        assert_eq!(
            project_lon_lat(f64::NAN, 4.0, 72.0, 73.0, 3.0, 4.0, 600.0, 400.0, 24.0),
            Err(OrganismError::NonFiniteInput)
        );
        assert_eq!(
            project_lon_lat(73.0, 4.0, 73.0, 73.0, 3.0, 4.0, 600.0, 400.0, 24.0),
            Err(OrganismError::InvalidBounds)
        );
    }
}
