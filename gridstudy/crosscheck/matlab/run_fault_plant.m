% Severe fault on the 880 MVA renewable plant as a three-phase circuit, written separately from stability/fault_emt.py.
% Nodal solution of the abc network (backward Euler, 1 us), sampled control at 100 us with one sample of delay.
% Reads results/emt/fault_plant/case.csv and writes matlab_<case>.csv there. Run from any folder.
out=fullfile(fileparts(mfilename('fullpath')),'..','..','..','results','emt','fault_plant');
T=readtable(fullfile(out,'case.csv'),'ReadRowNames',true); names=T.Properties.VariableNames; R=cell(1,numel(names));
parfor c=1:numel(names)
    p=cell2struct(num2cell(T.(names{c})),T.Properties.RowNames); R{c}=plant(p,3.5,1e-6);
end
for c=1:numel(names)
    writetable(array2table(R{c}(R{c}(:,1)>=1.5,:),'VariableNames',{'t','v','i','p','q','v_poi','i_phase_peak'}),fullfile(out,['matlab_' names{c} '.csv']));
    fprintf('%s: %d samples, terminal voltage after clearing up to %.4f pu\n',names{c},size(R{c},1),max(R{c}(R{c}(:,1)>T{'t_off',names{c}},2)));
end

function r=plant(p,tend,dt)
w=2*pi*60; Ts=100e-6; ns=round(Ts/dt); N=round(tend/dt); a=exp(2j*pi/3); RD=.15;
rot=[1;conj(a);a]; sv=@(x) 2/3*[1 a conj(a)]*x;                       % space vector of three phase values
gl=@(rr,x) 1/(rr+x/w/dt); C=p.cf/w;                                   % backward Euler branch conductances
Gf=gl(p.rf,p.xf); Gt=gl(p.r_tr,p.x_tr); Gg=gl(p.r_grid,p.x_grid); Gl=gl(p.r_line,p.x_line); Gx=gl(p.r_fault,p.x_fault); Gc=1/(RD+dt/C);
kf=p.xf/w/dt; kt=p.x_tr/w/dt; kg=p.x_grid/w/dt; kl=p.x_line/w/dt; kx=p.x_fault/w/dt;
[iff,it,ig,il,ix]=deal(zeros(3,1)); vc=p.vref*real(rot); flt=false(3,1); lin=true(3,1); M=ymat(flt,lin);
n=0; r=nan(floor(N/ns)+1,7); pk=0; un=p.vref*real(rot); ur=un; v=zeros(7,1); v(1:3)=un;
th=0; xw=0; vm=p.vref; vh=p.vref; iqr=p.q0/p.vref; ipr=p.p0/p.vref; vff=complex(p.vref); xi=0j; lowest=inf; done=false; left=0;
lim=@(x,m) max(-m,min(m,x)); wc=2*pi*300;
for k=0:N-1
    t=k*dt; pk=max(pk,max(abs(iff)));
    if mod(k,ns)==0                                                   % control
        vt=sv(v(1:3)); ic=sv(iff); d=exp(-1j*(w*t+th)); vd=vt*d; id=ic*d; va=abs(vt); n=n+1; S=vt*conj(ic);
        r(n,:)=[t va abs(ic) real(S) imag(vt*conj(sv(it))) abs(sv(v(4:6))) pk]; pk=0;
        on=va>=p.vfrz; dw=lim(on*p.kppll*imag(vd)+xw,p.wmax);
        e=p.vref-vm; if p.quick==1, e=p.vref-max(vm,vh); end
        e=sign(e)*max(abs(e)-p.db,0);
        iq=lim(iqr+lim(p.k*e,p.iqmax)-p.khv*max(vh-p.volim,0),p.imax); ip=lim(ipr,sqrt(p.imax^2-iq^2));
        ref=ip-1j*iq+1j*p.cf*vm; ref=ref*min(1,p.imax/max(abs(ref),1e-9)); er=ref-id;
        u=vff+wc*p.xf/w*er+xi+1j*p.xf*id; sat=abs(u)>p.vcmax; u=u*min(1,p.vcmax/abs(u));
        ur=un; un=real(u*exp(1j*(w*t+th+1.5*w*Ts))*rot);
        vl=max(vm,.01); want=lim(p.p0/vl,p.imax);
        if vm<=.4, want=0; elseif vm<p.brkpt, want=lim(want,(vm-.4)*1.22/(p.brkpt-.4)); end
        if va>p.vdip && va<p.vup, iqr=iqr+Ts*(p.q0/vl-iqr)/p.tiq; end
        ipr=ipr+Ts*min((want-ipr)/p.te,p.ramp); if ~sat, xi=xi+Ts*wc*p.rf*20*er; end
        if on && abs(xw)<p.wmax, xw=xw+Ts*p.kipll*imag(vd); end
        th=th+Ts*dw; tm=p.trv; if left>1e-9, tm=p.thv; end
        vm=vm+(1-exp(-Ts/tm))*(va-vm); vh=vh+(1-exp(-Ts/p.thv))*(va-vh); vff=vff+(1-exp(-Ts*2*pi*400))*(vd-vff);
        if p.quick==2                                                 % one withdrawal per dip, when the voltage returns
            low=vh<p.vdip; back=~done && ((low && vh>min(lowest,vh)+p.vrise) || (~low && isfinite(lowest)));
            left=max(left-Ts,0); if back, vm=max(vm,p.vref); left=p.twin; end      % the slow filter follows fast for this time
            if low, lowest=min(lowest,vh); done=done||back; else, lowest=inf; done=false; end
        end
    end
    t=t+dt; f0=flt; l0=lin;                                           % network at the end of the step
    if k+1==round(p.t_on/dt), flt(:)=true; end
    e1=real((p.e_grid_re+1j*p.e_grid_im)*exp(1j*w*t)*rot); e2=real((p.e_line_re+1j*p.e_line_im)*exp(1j*w*t)*rot); u=ur-mean(ur);
    if any(flt~=f0), M=ymat(flt,lin); end
    hf=Gf*kf*iff; ht=Gt*kt*it; hg=Gg*kg*ig; hl=Gl*kl*il.*lin; hx=Gx*kx*ix.*flt;
    J=[Gf*u+hf+Gc*vc-ht; ht-hg+Gg*e1-hl+Gl*e2.*lin-hx; sum(hx)]; v=M*J; vT=v(1:3); vP=v(4:6);
    ic1=Gc*(vT-vc); vc=vc+dt/C*ic1; iff=Gf*(u-vT)+hf; it=Gt*(vT-vP)+ht; ig=Gg*(vP-e1)+hg;
    l1=(Gl*(vP-e2)+hl).*lin; x1=(Gx*(vP-v(7))+hx).*flt;
    if t>=p.t_off                                                     % each phase opens at its own current zero
        flt=flt&~(x1.*ix<=0); lin=lin&~(l1.*il<=0);
        if nnz(flt)==1, flt(:)=false; end
        if any(flt~=f0)||any(lin~=l0), M=ymat(flt,lin); end
    end
    il=l1.*lin; ix=x1.*flt;
end
r=r(1:n,:);
    function Y=ymat(s,q)
        Y=zeros(7);
        for m=1:3
            Y(m,m)=Gf+Gc+Gt; Y(m,m+3)=-Gt; Y(m+3,m)=-Gt; Y(m+3,m+3)=Gt+Gg+Gl*q(m)+Gx*s(m); Y(m+3,7)=-Gx*s(m); Y(7,m+3)=-Gx*s(m);
        end
        Y(7,7)=Gx*sum(s)+1e-7; Y=inv(Y);
    end
end
