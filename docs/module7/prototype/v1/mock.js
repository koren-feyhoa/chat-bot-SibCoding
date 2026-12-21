(()=>{
// Isolated prototype only. No network requests or real personal data.
const mid=()=>crypto.randomUUID();
const place="10000000-0000-4000-8000-000000000001", client="10000000-0000-4000-8000-000000000003";
const spaces=[{id:place,name:"СибКодинг · аудитория A",google_calendar_id:"demo.invalid"}];
const users=[{id:client,fullname:"Алексей Иванов",role:"client",platform:"tg",platform_user_id:101},{id:mid(),fullname:"Мария Смирнова",role:"admin",space_id:place,platform:"tg",platform_user_id:102}];
const bookings=[{id:mid(),user_id:client,space_id:place,start_time:"2027-01-15T10:00:00+07:00",end_time:"2027-01-15T11:00:00+07:00",description:"Подготовка проекта",status:"pending",created_at:new Date().toISOString(),reject_reason:null,calendar_event_id:null}],notes=[];
window.prototypeApi=async (path,options,key)=>{
  if(key!=="demo")throw Object.assign(new Error("Введите учебный ключ demo."),{status:401});
  const u=new URL(path,"http://prototype.invalid"), [_,resource,id]=u.pathname.split("/");
  let source={spaces,users,bookings,notifications:notes,"admin-logs":[]}[resource];
  if(options.method==="POST"){let data=JSON.parse(options.body);if(data.end_time<=data.start_time)throw Object.assign(new Error("Конец должен быть позже начала."),{status:422});
    let b={...data,id:mid(),status:"pending",created_at:new Date().toISOString(),reject_reason:null,calendar_event_id:null};bookings.push(b);notes.push({id:mid(),booking_id:b.id,message:"Новая заявка",created_at:b.created_at});return b;}
  if(options.method==="PATCH"){let b=bookings.find(x=>x.id===id);Object.assign(b,JSON.parse(options.body));notes.push({id:mid(),booking_id:b.id,message:"Статус изменён (демо)",created_at:new Date().toISOString()});return b;}
  if(id)return source.find(x=>x.id===id);return source.filter(x=>["status","booking_id"].every(k=>!u.searchParams.get(k)||x[k]===u.searchParams.get(k)));
};

})();
