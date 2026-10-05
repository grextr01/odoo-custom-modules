import { contextualUtilsService } from "@point_of_sale/app/utils/contextual_utils_service";
import { formatCurrency as webFormatCurrency, currencies } from "@web/core/currency";
import { patch } from "@web/core/utils/patch";

patch(contextualUtilsService, {
    start(env, { pos }) {
        const res = super.start(...arguments);
        const originalFormatCurrency = env.utils.formatCurrency;

        env.utils.formatCurrency = (value, currencyOrHasSymbol = true, hasSymbol = true) => {
            let targetCurrencyId = null;
            let showSymbol = true;

            if (currencyOrHasSymbol && typeof currencyOrHasSymbol === "object") {
                targetCurrencyId = currencyOrHasSymbol.id;
                showSymbol = (hasSymbol !== undefined) ? Boolean(hasSymbol) : true;
                if (targetCurrencyId) {
                    currencies[targetCurrencyId] = {
                        id: targetCurrencyId,
                        symbol: currencyOrHasSymbol.symbol || currencyOrHasSymbol.name || "$",
                        position: currencyOrHasSymbol.position || "before",
                        digits: [69, currencyOrHasSymbol.decimal_places !== undefined ? currencyOrHasSymbol.decimal_places : 2],
                    };
                }
            } else if (typeof currencyOrHasSymbol === "number") {
                targetCurrencyId = currencyOrHasSymbol;
                showSymbol = (hasSymbol !== undefined) ? Boolean(hasSymbol) : true;
            } else if (typeof currencyOrHasSymbol === "boolean") {
                showSymbol = currencyOrHasSymbol;
            }

            if (targetCurrencyId) {
                // Ensure currency is registered in session currencies from pos models if available
                if (!currencies[targetCurrencyId] && pos?.models?.["res.currency"]) {
                    const c = pos.models["res.currency"].get(targetCurrencyId);
                    if (c) {
                        currencies[targetCurrencyId] = {
                            id: c.id,
                            symbol: c.symbol || c.name || "$",
                            position: c.position || "before",
                            digits: [69, c.decimal_places !== undefined ? c.decimal_places : 2],
                        };
                    }
                }
                return webFormatCurrency(value, targetCurrencyId, {
                    noSymbol: !showSymbol,
                });
            }
            return originalFormatCurrency(value, showSymbol);
        };

        return res;
    },
});
