!======================================================================
! Control of the 880 MVA renewable plant (1) and of the 288 MVA wind plant
! (2) at the same grid connection, for the severe fault there, solved by
! EMTDC. Same settings as Regc in
! gridstudy/stability/rms_solver.py, written as a sampled control:
! 100 us sampling, one sample of delay. Settings and the network
! equivalent come from plant.in, written by crosscheck/fault_plant.py.
! Per unit on the rating of each plant and 34.5 kV.
!======================================================================
      SUBROUTINE PLANT_SET(IWHAT,R,L)
! Resistance (ohm) and inductance (H) of branch kind IWHAT:
! 1 transformer, 2 grid after the fault, 3 opened line, 4 fault,
! 5 transformer of plant 2
      IMPLICIT NONE
      INTEGER IWHAT,I,IOK
      REAL R,L,P(51),ZB
      COMMON /PLANTIN/ P
      SAVE /PLANTIN/
      IF (IWHAT .EQ. 1) THEN
        OPEN(UNIT=77,FILE='plant.in',STATUS='OLD',IOSTAT=IOK)
        IF (IOK .NE. 0) STOP 'plant.in is missing'
        DO I = 1,51
          READ(77,*) P(I)
        ENDDO
        CLOSE(77)
      ENDIF
      ZB = 34.5**2/880.0
      I = 2*IWHAT-1
      IF (IWHAT .EQ. 5) THEN
        I = 46
        ZB = ZB/P(45)
      ENDIF
      R = P(I)*ZB
      L = P(I+1)*ZB/(2.0*3.14159265358979323846*60.0)
      RETURN
      END
!======================================================================
      SUBROUTINE PLANT_CTRL(T,DT,V,A,VP,B,U,E,D,IFLT,ILIN)
! V, A terminal voltage and converter current of each plant, VP voltage at
! the grid connection, B transformer current of plant 1 (kV, kA). Returns converter, grid and line source voltages
! and the switch commands: 1 closed, 0 open
      IMPLICIT NONE
      REAL T,DT,V(3,2),A(3,2),VP(3),B(3),U(3,2),E(3),D(3)
      INTEGER IFLT,ILIN
      REAL P(51)
      COMMON /PLANTIN/ P
      REAL PI,WB,VB,TS
      PARAMETER (PI=3.14159265358979323846, WB=2.0*PI*60.0)
      PARAMETER (TS=100.0E-6)
      COMPLEX J,AL,ROT(3),EA,ED,VT,IC,VG,IG,R0,VD,CD,REF,ER,UU,S
      COMPLEX VF(2),XI(2)
      REAL TH(2),XW(2),VM(2),VH(2),IQR(2),IPR(2),VABS,DW,ERR,IQ,IP
      REAL QM,WANT,VL,M,CAP,WC,FF,OUT(6)
      REAL KPC,KIC,LC,UN(3,2),UR(3,2),IPK,X,DB,PL,PI0(2),Q0(2),IB(2)
      REAL XF,RF,CF,KV,IQMAX,VDIP,VUP,TRV,TIQ,TE,KPPLL,KIPLL,WMAX
      REAL VFRZ,ZEROX,BRKPT,LVPL1,RAMP,VOLIM,KHV,THV,QUICK,VCMAX
      REAL TON,TOFF,VRISE,VLOW(2),TWIN,LEFT(2),TM,VREF(2)
      INTEGER K,N,I
      LOGICAL TRACK,SAT,BACK,DONE(2)
      SAVE TH,XW,VM,VH,IQR,IPR,UN,UR,VF,XI,N,IPK,VLOW,DONE,LEFT
!
      VB = 34.5*SQRT(2.0/3.0)
      IB(1) = 880.0/34.5*SQRT(2.0/3.0)
      IB(2) = IB(1)*P(45)
      J = CMPLX(0.0,1.0)
      AL = CMPLX(-0.5,SQRT(3.0)/2.0)
      ROT(1) = CMPLX(1.0,0.0)
      ROT(2) = CONJG(AL)
      ROT(3) = AL
      EA = CMPLX(P(9),P(10))
      ED = CMPLX(P(11),P(12))
      PI0(1) = P(13)
      Q0(1) = P(14)
      VREF(1) = P(15)
      PI0(2) = P(48)
      Q0(2) = P(49)
      VREF(2) = P(50)
      WC = 2.0*PI*P(43)
      FF = 2.0*PI*P(44)
      TON = P(16)
      TOFF = P(17)
      RF = P(18)
      XF = P(19)
      CF = P(20)
      VCMAX = P(21)
      CAP = P(22)
      KV = P(23)
      DB = P(24)
      IQMAX = P(25)
      VDIP = P(26)
      VUP = P(27)
      TRV = P(28)
      TIQ = P(29)
      TE = P(30)
      KPPLL = P(31)
      KIPLL = P(32)
      WMAX = P(33)
      VFRZ = P(34)
      BRKPT = P(35)
      RAMP = P(36)
      VOLIM = P(37)
      KHV = P(38)
      THV = P(39)
      QUICK = P(40)
      VRISE = P(41)
      TWIN = P(42)
      ZEROX = 0.4
      LVPL1 = 1.22
      LC = XF
! start in the settled state of the controls
      IF (T .LT. 0.5*DT) THEN
        N = -1
        IPK = 0.0
        TH(1) = 0.0
        TH(2) = P(51)
        DO I = 1,2
          XW(I) = 0.0
          VM(I) = VREF(I)
          VH(I) = VREF(I)
          IQR(I) = Q0(I)/VREF(I)
          IPR(I) = PI0(I)/VREF(I)
          VF(I) = CMPLX(VREF(I),0.0)
          XI(I) = CMPLX(0.0,0.0)
          VLOW(I) = 9.0
          DONE(I) = .FALSE.
          LEFT(I) = 0.0
          DO K = 1,3
            UN(K,I) = VREF(I)*REAL(EXP(J*TH(I))*ROT(K))
            UR(K,I) = UN(K,I)
          ENDDO
        ENDDO
        OPEN(UNIT=78,FILE='plant.csv',STATUS='UNKNOWN')
      ENDIF
!
! ---- fault between TON and TOFF, then the faulted line opens
      IFLT = 0
      IF (T.GE.TON .AND. T.LT.TOFF) IFLT = 1
      ILIN = 1
      IF (T .GE. TOFF) ILIN = 0
      DO K = 1,3
        E(K) = VB*REAL(EA*EXP(J*WB*T)*ROT(K))
        D(K) = VB*REAL(ED*EXP(J*WB*T)*ROT(K))
      ENDDO
!
! ---- sampled control
      IPK = MAX(IPK,ABS(A(1,1))/IB(1),ABS(A(2,1))/IB(1),ABS(A(3,1))/IB(1))
      IF (INT((T+0.5*DT)/TS) .GT. N) THEN
        N = INT((T+0.5*DT)/TS)
        DO I = 1,2
        VT = 2.0/3.0*(V(1,I)+AL*V(2,I)+CONJG(AL)*V(3,I))/VB
        IC = 2.0/3.0*(A(1,I)+AL*A(2,I)+CONJG(AL)*A(3,I))/IB(I)
        R0 = EXP(-J*(WB*T+TH(I)))
        VD = VT*R0
        CD = IC*R0
        VABS = ABS(VT)
        IF (I .EQ. 1) THEN
          VG = 2.0/3.0*(VP(1)+AL*VP(2)+CONJG(AL)*VP(3))/VB
          IG = 2.0/3.0*(B(1)+AL*B(2)+CONJG(AL)*B(3))/IB(1)
          S = VT*CONJG(IC)
          OUT(1) = VABS
          OUT(2) = ABS(IC)
          OUT(3) = REAL(S)
          OUT(4) = AIMAG(VT*CONJG(IG))
          OUT(5) = ABS(VG)
          OUT(6) = IPK
        ELSEIF (T .GE. TON-0.5) THEN
          WRITE(78,90) T,(OUT(K),K=1,6),VABS,ABS(IC)
        ENDIF
   90   FORMAT(F9.5,8(',',F10.6))
        IPK = 0.0
        TRACK = VABS .GE. VFRZ
        DW = XW(I)
        IF (TRACK) DW = DW+KPPLL*AIMAG(VD)
        DW = MAX(-WMAX,MIN(WMAX,DW))
! reactive current: plant order plus voltage support
        ERR = VREF(I)-VM(I)
        IF (QUICK .GT. 0.5 .AND. QUICK .LT. 1.5) ERR = VREF(I)-MAX(VM(I),VH(I))
        IF (ERR .GT. DB) THEN
          ERR = ERR-DB
        ELSEIF (ERR .LT. -DB) THEN
          ERR = ERR+DB
        ELSE
          ERR = 0.0
        ENDIF
        IQ = IQR(I)+MAX(-IQMAX,MIN(IQMAX,KV*ERR))
        IQ = IQ-KHV*MAX(VH(I)-VOLIM,0.0)
        IQ = MAX(-CAP,MIN(CAP,IQ))
        QM = SQRT(MAX(CAP**2-IQ**2,0.0))
        IP = MAX(-QM,MIN(QM,IPR(I)))
        REF = CMPLX(IP,-IQ+CF*VM(I))
        IF (ABS(REF) .GT. CAP) REF = REF*CAP/ABS(REF)
! current controller
        KPC = WC*LC/WB
        KIC = WC*RF*20.0
        ER = REF-CD
        UU = VF(I)+KPC*ER+XI(I)+J*LC*CD
        SAT = ABS(UU) .GT. VCMAX
        IF (SAT) UU = UU*VCMAX/ABS(UU)
        DO K = 1,3
          UR(K,I) = UN(K,I)
          UN(K,I) = REAL(UU*EXP(J*(WB*T+TH(I)+1.5*WB*TS))*ROT(K))
        ENDDO
! states for the next sample
        VL = MAX(VM(I),0.01)
        WANT = MAX(-CAP,MIN(CAP,PI0(I)/VL))
        IF (VM(I) .LE. ZEROX) THEN
          WANT = 0.0
        ELSEIF (VM(I) .LT. BRKPT) THEN
          M = (VM(I)-ZEROX)*LVPL1/(BRKPT-ZEROX)
          WANT = MAX(-M,MIN(M,WANT))
        ENDIF
        IF (.NOT.(VABS.LE.VDIP .OR. VABS.GE.VUP)) &
     &    IQR(I) = IQR(I)+TS*(Q0(I)/VL-IQR(I))/TIQ
        IPR(I) = IPR(I)+TS*MIN((WANT-IPR(I))/TE,RAMP)
        IF (.NOT. SAT) XI(I) = XI(I)+TS*KIC*ER
        IF (TRACK .AND. ABS(XW(I)) .LT. WMAX) XW(I) = XW(I)+TS*KIPLL*AIMAG(VD)
        TH(I) = TH(I)+TS*DW
        TM = TRV
        IF (LEFT(I) .GT. 1.0E-9) TM = THV
        VM(I) = VM(I)+(1.0-EXP(-TS/TM))*(VABS-VM(I))
        VH(I) = VH(I)+(1.0-EXP(-TS/THV))*(VABS-VH(I))
        VF(I) = VF(I)+(1.0-EXP(-TS*FF))*(VD-VF(I))
! one withdrawal per dip, when the voltage returns: restart the slow filter
! at the reference and let it follow fast for the time TWIN
        IF (QUICK .GT. 1.5) THEN
          IF (VH(I) .LT. VDIP) THEN
            VLOW(I) = MIN(VLOW(I),VH(I))
            BACK = .NOT.DONE(I) .AND. VH(I) .GT. VLOW(I)+VRISE
            IF (BACK) DONE(I) = .TRUE.
          ELSE
            BACK = .NOT.DONE(I) .AND. VLOW(I) .LT. 8.0
            VLOW(I) = 9.0
            DONE(I) = .FALSE.
          ENDIF
          LEFT(I) = MAX(LEFT(I)-TS,0.0)
          IF (BACK) THEN
            VM(I) = MAX(VM(I),VREF(I))
            LEFT(I) = TWIN
          ENDIF
        ENDIF
        ENDDO
      ENDIF
      DO I = 1,2
        X = (UR(1,I)+UR(2,I)+UR(3,I))/3.0
        DO K = 1,3
          U(K,I) = VB*(UR(K,I)-X)
        ENDDO
      ENDDO
      RETURN
      END
