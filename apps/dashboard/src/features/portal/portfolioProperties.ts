/** Synthetic display examples. Never imported into the publication store or represented as live offers. */
export const portfolioProperties=[
 {slug:'cedar-marina-apartment',name:'Cedar Marina Apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2400000,beds:2,baths:2,area:1240,image:'marina.webp',amenities:['Illustrative balcony','Example shared pool','Example parking space']},
 {slug:'pearl-garden-villa',name:'Pearl Garden Villa',location:'Dubai villa communities',type:'Villa',purpose:'Sale',price:4600000,beds:4,baths:4,area:3150,image:'villa.webp',amenities:['Illustrative garden','Example family lounge','Example covered parking']},
 {slug:'harbour-studio',name:'Harbour Studio',location:'Dubai South',type:'Studio',purpose:'Rent',price:65000,beds:0,baths:1,area:470,image:'reference/interior.avif',amenities:['Example fitted kitchen','Illustrative shared gym','Example allocated parking']},
 {slug:'cedar-city-residence',name:'Cedar City Residence',location:'Downtown Dubai',type:'Apartment',purpose:'Sale',price:1950000,beds:1,baths:2,area:860,image:'skyline.webp',amenities:['Illustrative city outlook','Example concierge','Example shared pool']},
 {slug:'pearl-family-townhome',name:'Pearl Family Townhome',location:'Dubai South',type:'Townhouse',purpose:'Rent',price:185000,beds:3,baths:3,area:2210,image:'reference/residences.avif',amenities:['Example courtyard','Illustrative community paths','Example study area']},
 {slug:'cedar-waterfront-suite',name:'Cedar Waterfront Suite',location:'Dubai Marina',type:'Apartment',purpose:'Rent',price:145000,beds:2,baths:2,area:1180,image:'luxury-waterfront-concept.webp',amenities:['Illustrative waterfront setting','Example shared fitness room','Example balcony']}
] as const;
export function portfolioEnquiry(p:typeof portfolioProperties[number]){return '/enquire?source=home&purpose='+p.purpose+'&interest='+encodeURIComponent('Fictional portfolio example: '+p.name);}
