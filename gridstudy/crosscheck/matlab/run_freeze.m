% Does holding the grid-forming angle during current limiting stop the pole slip on a strong grid?
% Three-phase dip to 0.3 pu for 150 ms, averaged bridge, three versions of the control. Writes results/emt/matlab/freeze.csv
w0=2*pi*60; t1=1.9; t2=2.05; scr=[2 3 5 10 20]; o=struct('p0',1,'dt',10e-6,'tend',6.05,'pwm',false); D=table; name={'as designed','angle held','angle held, current reference clamped'};
o.src=@(t,ph)(1-0.7*(t>=t1&&t<t2))*cos(w0*t+ph);
for z=0:2
    o.freeze=z; r=emt_abc(1,scr,10,10,o); k=round(1/60/100e-6); ps=movmean(r.p,k); vs=movmean(r.v,k); po=r.t>=t2+0.02; l=r.t>5.85; b=r.t>1.8&r.t<1.88;
    for c=1:numel(scr)
        in=abs(ps(:,c) -1)<0.05; q=find(~in&r.t>=t2,1,'last'); ok=all(abs(ps(l,c) -1)<0.05)&&all(vs(l,c)>0.9);
        D=[D;{name{z+1},scr(c),mean(ps(b,c)),min(ps(po,c)),max(ps(po,c)),max(max(r.ipk(po,c))),1000*(r.t(q)-t2),ok}]; %#ok<AGROW>
    end
end
D.Properties.VariableNames={'control','scr','p_before','p_min_after','p_max_after','i_peak_after','settling_ms','settled'};
writetable(D,fullfile(fileparts(mfilename('fullpath')),'..','..','..','results','emt','matlab','freeze.csv')); disp(D)
