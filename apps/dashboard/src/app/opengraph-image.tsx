import {ImageResponse} from 'next/og';
export const alt='Dubai Property Developers — local portfolio';
export const size={width:1200,height:630};
export const contentType='image/png';
export default function Image(){return new ImageResponse(<div style={{width:'100%',height:'100%',display:'flex',flexDirection:'column',justifyContent:'center',padding:'80px',background:'#031329',color:'#ffffff',borderBottom:'18px solid #d7a64d'}}><div style={{display:'flex',fontSize:24,color:'#d7a64d',letterSpacing:4}}>PROPERTY DISCOVERY · LOCAL PORTFOLIO</div><div style={{display:'flex',fontSize:76,fontWeight:700,marginTop:34}}>DUBAI PROPERTY</div><div style={{display:'flex',fontSize:76,fontWeight:700}}>DEVELOPERS</div><div style={{display:'flex',fontSize:30,marginTop:35}}>Explore. Prepare your brief. Keep the next step clear.</div></div>,size);}
