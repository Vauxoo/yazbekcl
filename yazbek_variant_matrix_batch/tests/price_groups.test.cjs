const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(root,'static/src/js/yazbek_price_groups.js'),'utf8');
const getPriceGroups=vm.runInNewContext(source.replace('export function','function')+'\ngetPriceGroups');
let checks=0;
function check(name,fn){fn();checks++;console.log('OK '+name);}
const make=(rows)=>new Map([[1,new Map(rows.map(([id,r])=>[id,{referencePrice:r}]))],[2,new Map(rows.map(([id,,w])=>[id,{referencePrice:w}]))]]);
const groupMap=new Map([[10,'white'],[20,'colors'],[30,'white']]);
const calc=(rows,groups=groupMap,rounding=.01)=>Array.from(getPriceGroups(make(rows),groups,1,2,rounding),x=>({...x}));
check('white cheaper',()=>assert.deepEqual(calc([[10,60,40],[20,75,50]]).map(x=>x.key),['white','colors']));
check('white more expensive',()=>assert.equal(calc([[10,90,70],[20,75,50]])[0].retail,90));
check('equal minima',()=>assert.equal(calc([[10,60,40],[20,60,40]])[0].key,'all'));
check('retail-only difference',()=>assert.equal(calc([[10,60,40],[20,61,40]]).length,2));
check('wholesale-only difference',()=>assert.equal(calc([[10,60,40],[20,60,41]]).length,2));
check('only colors',()=>assert.equal(calc([[20,60,40]])[0].label,'COLORES'));
check('only white',()=>assert.equal(calc([[10,60,40]])[0].label,'BLANCO'));
check('no color attribute',()=>assert.equal(calc([[10,60,40]],new Map([[10,'prices']]))[0].label,'PRECIOS'));
check('different sizes use independent minima',()=>{const g=calc([[10,60,45],[30,70,40],[20,75,55]]);assert.equal(g[0].retail,60);assert.equal(g[0].wholesale,40);});
check('currency precision',()=>assert.equal(calc([[10,60.000001,40],[20,60,40]])[0].key,'all'));
check('currency increment',()=>assert.equal(calc([[10,60.01,40],[20,60.02,40]],groupMap,.05)[0].key,'all'));
check('missing group fallback',()=>assert.equal(calc([[10,60,40],[99,70,50]])[0].key,'prices'));
check('missing reference fallback',()=>assert.equal(calc([[10,60,40],[20,NaN,50]])[0].key,'prices'));
check('unavailable/archived row fallback excludes zero',()=>{const g=calc([[10,60,40],[99,0,0]]);assert.equal(g[0].key,'prices');assert.equal(g[0].retail,60);});
let matrix=fs.readFileSync(path.join(root,'static/src/js/yazbek_variant_matrix.js'),'utf8');
matrix=matrix.replace(/^import .*;$/gm,'').split('\nregistry\n')[0];
const Matrix=vm.runInNewContext(matrix+'\nYazbekVariantMatrix',{Interaction:class{},getPriceGroups,console});
const instance=Object.create(Matrix.prototype);
const columns=Array.from({length:2},()=>['retail','wholesale'].map(t=>({dataset:{tariff:t},flags:{},classList:{toggle(k,v){this.owner.flags[k]=v;}},badge:{hidden:true},querySelector(){return this.badge;}}))).flat();
columns.forEach(c=>c.classList.owner=c);
instance.el={querySelector:()=>({querySelectorAll:()=>columns})};
check('11 to 12 and 12 to 11 across both cards',()=>{
 for(const name of ['Menudeo','Mayoreo','Menudeo']) {
  instance._updateGroupedCardActiveState({pricelistName:name});
  for(const c of columns)assert.equal(c.badge.hidden,c.dataset.tariff!==(name==='Mayoreo'?'wholesale':'retail'));
 }
});
check('special customer hides all active markers',()=>{instance._updateGroupedCardActiveState({special:true});assert.ok(columns.every(c=>c.badge.hidden));});
check('visual loading does not request prices',()=>{instance._updateGroupedCardActiveState({pricelistName:'Mayoreo'},true);assert.ok(columns.every(c=>c.flags['is-loading']));});
check('existing global quantity and tariff logic retained',()=>{assert.ok(matrix.includes('_getPricingTarget(wrapper)'));assert.ok(matrix.includes('this._getPricingTarget(\n'));});
check('no RPC in group aggregation or rendering',()=>{
 assert.ok(!source.includes('rpc('));
 const methods=matrix.slice(matrix.indexOf('    _updateGroupedCardActiveState('),matrix.indexOf('    _getReferencePriceFromCells('));
 assert.ok(!methods.includes('rpc('));assert.ok(methods.includes('this._groupedCardsSource === this._batchPrices'));
});
check('no new change_pricelist calls',()=>assert.ok(!matrix.includes('rpc("/shop/change_pricelist')));
(async()=>{
 let requests=0;
 const BatchMatrix=vm.runInNewContext(matrix+'\nYazbekVariantMatrix',{Interaction:class{},getPriceGroups,console:{info(){}},rpc:async(route,args)=>{
  requests++;assert.equal(route,'/yazbek/matrix/variants/batch');
  const prices=Object.fromEntries(args.pricelist_ids.map(id=>[String(id),Object.fromEntries(args.items.map(item=>[String(item.product_id),{referencePrice:id===1?60:40}]))]));
  return {prices,variantGroups:Object.fromEntries(args.items.map(item=>[String(item.product_id),'white']))};
 }});
 const batch=Object.create(BatchMatrix.prototype);
 Object.assign(batch,{_batchPrices:new Map(),_referencePriceCache:new Map(),_pricingConfig:{retailPricelistId:1,wholesalePricelistId:2},_saleMode:'units',_batchRequests:0});
 const wrapper={querySelectorAll:()=>Array.from({length:198},(_,i)=>({dataset:{productId:String(i+1)}}))};
 await batch._ensureBatchPrices(wrapper,57);
 assert.equal(requests,8);assert.equal(batch._variantPriceGroups.size,198);
 await batch._ensureBatchPrices(wrapper,57);assert.equal(requests,8);
 checks++;console.log('OK 198 variants use 8 shared batches; repeated load uses cache');
 console.log(checks+' checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
