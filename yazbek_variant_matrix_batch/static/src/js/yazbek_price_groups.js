/** @odoo-module **/
/** Pure aggregation of immutable reference prices. No HTTP or inventory access. */
export function getPriceGroups(prices, groups, retailId, wholesaleId, rounding = 0.01) {
    const retail = prices.get(retailId), wholesale = prices.get(wholesaleId);
    const general = [{key: 'prices', label: 'PRECIOS', retail: minimum(retail), wholesale: minimum(wholesale)}];
    if (!retail?.size || !wholesale?.size) return general;
    const buckets = new Map();
    for (const [id, info] of retail) {
        const key = groups.get(id);
        const r = Number(info.referencePrice), w = Number(wholesale.get(id)?.referencePrice);
        // Missing/inactive/error rows cannot become an invented group or zero minimum.
        if (!['white', 'colors', 'prices'].includes(key) || !Number.isFinite(r) ||
            !Number.isFinite(w) || r <= 0 || w <= 0) return general;
        const bucket = buckets.get(key) || {key, retail: Infinity, wholesale: Infinity};
        bucket.retail = Math.min(bucket.retail, r);
        bucket.wholesale = Math.min(bucket.wholesale, w);
        buckets.set(key, bucket);
    }
    if (buckets.has('prices') && buckets.size > 1) return general;
    const white = buckets.get('white'), colors = buckets.get('colors');
    const step = Number(rounding) > 0 ? Number(rounding) : 0.01;
    const same = (a, b) => Math.round((a + Number.EPSILON) / step) === Math.round((b + Number.EPSILON) / step);
    if (white && colors && same(white.retail, colors.retail) && same(white.wholesale, colors.wholesale)) {
        return [{key: 'all', label: 'TODOS LOS COLORES', retail: Math.min(white.retail, colors.retail), wholesale: Math.min(white.wholesale, colors.wholesale)}];
    }
    return ['white', 'colors', 'prices'].filter(key => buckets.has(key)).map(key => ({
        ...buckets.get(key), label: {white: 'BLANCO', colors: 'COLORES', prices: 'PRECIOS'}[key],
    }));
}
function minimum(rows) {
    let value = Infinity;
    for (const info of rows?.values() || []) {
        const price = Number(info.referencePrice);
        if (Number.isFinite(price) && price > 0) value = Math.min(value, price);
    }
    return Number.isFinite(value) ? value : 0;
}
