import { ProductInfoBanner } from "@point_of_sale/app/components/product_info_banner/product_info_banner";
import { usePos } from "@point_of_sale/app/store/pos_hook";
import { patch } from "@web/core/utils/patch";

patch(ProductInfoBanner.prototype, {
    setup() {
        super.setup();
        this.pos = usePos();
    },

    get showLbpPrice() {
        return !!this.pos?.showLbpDualCurrency;
    },
    
    get lbpPriceFormatted() {
        const priceUSD = this.state.price_with_tax || 0.0;
        return this.pos.formatCounterAmount(priceUSD);
    }
});
