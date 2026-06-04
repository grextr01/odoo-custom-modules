import { ProductCard } from "@point_of_sale/app/generic_components/product_card/product_card";
import { usePos } from "@point_of_sale/app/store/pos_hook";
import { patch } from "@web/core/utils/patch";

patch(ProductCard.prototype, {
    setup() {
        super.setup();
        this.pos = usePos();
    },
    
    get priceFormatted() {
        return this.pos.getProductPriceFormatted(this.props.product);
    },
    
    get showLbpPrice() {
        return !!this.pos?.showLbpDualCurrency;
    },
    
    get lbpPriceFormatted() {
        const product = this.props.product;
        if (!product) {
            return "";
        }
        const priceUSD = this.pos.getProductPrice(product) || 0.0;
        return this.pos.formatCounterAmount(priceUSD);
    }
});
