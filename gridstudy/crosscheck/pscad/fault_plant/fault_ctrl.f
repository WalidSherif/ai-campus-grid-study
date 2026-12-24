!======================================================================
! Control of the 880 MVA renewable plant for the severe fault at its
! grid connection, solved by EMTDC. Same settings as Regc in
! gridstudy/stability/rms_solver.py, written as a sampled control:
! 100 us sampling, one sample of delay. Settings and the network
! equivalent come from plant.in, written by crosscheck/fault_plant.py.
! Per unit on 880 MVA and 34.5 kV.
!======================================================================
      SUBROUTINE PLANT_SET(IWHAT,R,L)
! Resistance (ohm) and inductance (H) of branch kind IWHAT:
! 1 transformer, 2 grid after the fault, 3 opened line, 4 fault
      IMPLICIT NONE
      INTEGER IWHAT,I,IOK
      REAL R,L,P(42),ZB
      COMMON /PLANTIN/ P
      SAVE /PLANTIN/
      IF (IWHAT .EQ. 1) THEN
        OPEN(UNIT=77,FILE='plant.in',STATUS='OLD',IOSTAT=IOK)
        IF (IOK .NE. 0) STOP 'plant.in is missing'
        DO I = 1,42
          READ(77,*) P(I)
        ENDDO
        CLOSE(77)
      ENDIF
      ZB = 34.5**2/880.0
      R = P(2*IWHAT-1)*ZB
      L = P(2*IWHAT)*ZB/(2.0*3.14159265358979323846*60.0)
      RETURN
      END
!======================================================================
      SUBROUTINE PLANT_CTRL(T,DT,V,A,VP,B,U,E,D,IFLT,ILIN)
! V, A terminal voltage and converter current, VP voltage at the grid
! connection, B transformer current (kV, kA). Returns converter, grid and line source voltages
! and the switch commands: 1 closed, 0 open
      IMPLICIT NONE
      REAL T,DT,V(3),A(3),VP(3),B(3),U(3),E(3),D(3)
      INTEGER IFLT,ILIN
      REAL P(42)
      COMMON /PLANTIN/ P
      REAL PI,WB,VB,IB,TS
      PARAMETER (PI=3.14159265358979323846, WB=2.0*PI*60.0)
      PARAMETER (TS=100.0E-6)
      COMPLEX J,AL,ROT(3),EA,ED,VT,IC,VG,IG,R0,VD,CD,REF,ER,UU,VF,XI,S
      REAL TH,XW,VM,VH,IQR,IPR,VABS,DW,ERR,IQ,IP,QM,WANT,VL,M,CAP
      REAL KPC,KIC,LC,UN(3),UR(3),IPK,X,DB,PL,PI0,Q0
      REAL XF,RF,CF,KV,IQMAX,VDIP,VUP,TRV,TIQ,TE,KPPLL,KIPLL,WMAX
      REAL VFRZ,ZEROX,BRKPT,LVPL1,RAMP,VOLIM,KHV,THV,QUICK,VCMAX,VREF
      REAL TON,TOFF,VRISE,VLOW,TWIN,LEFT,TM
      INTEGER K,N
      LOGICAL TRACK,SAT,BACK,DONE
      SAVE TH,XW,VM,VH,IQR,IPR,UN,UR,VF,XI,N,IPK,VLOW,DONE,LEFT
!
      VB = 34.5*SQRT(2.0/3.0)
      IB = 880.0/34.5*SQRT(2.0/3.0)
      J = CMPLX(0.0,1.0)
      AL = CMPLX(-0.5,SQRT(3.0)/2.0)
      ROT(1) = CMPLX(1.0,0.0)
      ROT(2) = CONJG(AL)
      ROT(3) = AL
      EA = CMPLX(P(9),P(10))
      ED = CMPLX(P(11),P(12))
      PI0 = P(13)
      Q0 = P(14)
      VREF = P(15)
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
        TH = 0.0
        XW = 0.0
        VM = VREF
        VH = VREF
        IQR = Q0/VREF
        IPR = PI0/VREF
        VF = CMPLX(VREF,0.0)
        XI = CMPLX(0.0,0.0)
        VLOW = 9.0
        DONE = .FALSE.
        LEFT = 0.0
        DO K = 1,3
          UN(K) = VREF*REAL(ROT(K))
          UR(K) = UN(K)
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
      IPK = MAX(IPK,ABS(A(1))/IB,ABS(A(2))/IB,ABS(A(3))/IB)
      IF (INT((T+0.5*DT)/TS) .GT. N) THEN
        N = INT((T+0.5*DT)/TS)
        VT = 2.0/3.0*(V(1)+AL*V(2)+CONJG(AL)*V(3))/VB
        IC = 2.0/3.0*(A(1)+AL*A(2)+CONJG(AL)*A(3))/IB
        VG = 2.0/3.0*(VP(1)+AL*VP(2)+CONJG(AL)*VP(3))/VB
        IG = 2.0/3.0*(B(1)+AL*B(2)+CONJG(AL)*B(3))/IB
        R0 = EXP(-J*(WB*T+TH))
        VD = VT*R0
        CD = IC*R0
        S = VT*CONJG(IC)
        VABS = ABS(VT)
        IF (T .GE. TON-0.5) WRITE(78,90) T,VABS,ABS(IC),REAL(S), &
     &     AIMAG(VT*CONJG(IG)),ABS(VG),IPK
   90   FORMAT(F9.5,6(',',F10.6))
        IPK = 0.0
        TRACK = VABS .GE. VFRZ
        DW = XW
        IF (TRACK) DW = DW+KPPLL*AIMAG(VD)
        DW = MAX(-WMAX,MIN(WMAX,DW))
! reactive current: plant order plus voltage support
        ERR = VREF-VM
        IF (QUICK .GT. 0.5 .AND. QUICK .LT. 1.5) ERR = VREF-MAX(VM,VH)
        IF (ERR .GT. DB) THEN
          ERR = ERR-DB
        ELSEIF (ERR .LT. -DB) THEN
          ERR = ERR+DB
        ELSE
          ERR = 0.0
        ENDIF
        IQ = IQR+MAX(-IQMAX,MIN(IQMAX,KV*ERR))
        IQ = IQ-KHV*MAX(VH-VOLIM,0.0)
        IQ = MAX(-CAP,MIN(CAP,IQ))
        QM = SQRT(MAX(CAP**2-IQ**2,0.0))
        IP = MAX(-QM,MIN(QM,IPR))
        REF = CMPLX(IP,-IQ+CF*VM)
        IF (ABS(REF) .GT. CAP) REF = REF*CAP/ABS(REF)
! current controller, 300 Hz
        KPC = 2.0*PI*300.0*LC/WB
        KIC = 2.0*PI*300.0*RF/WB*20.0*WB
        ER = REF-CD
        UU = VF+KPC*ER+XI+J*LC*CD
        SAT = ABS(UU) .GT. VCMAX
        IF (SAT) UU = UU*VCMAX/ABS(UU)
        DO K = 1,3
          UR(K) = UN(K)
          UN(K) = REAL(UU*EXP(J*(WB*T+TH+1.5*WB*TS))*ROT(K))
        ENDDO
! states for the next sample
        VL = MAX(VM,0.01)
        WANT = MAX(-CAP,MIN(CAP,PI0/VL))
        IF (VM .LE. ZEROX) THEN
          WANT = 0.0
        ELSEIF (VM .LT. BRKPT) THEN
          M = (VM-ZEROX)*LVPL1/(BRKPT-ZEROX)
          WANT = MAX(-M,MIN(M,WANT))
        ENDIF
        IF (.NOT.(VABS.LE.VDIP .OR. VABS.GE.VUP)) &
     &    IQR = IQR+TS*(Q0/VL-IQR)/TIQ
        IPR = IPR+TS*MIN((WANT-IPR)/TE,RAMP)
        IF (.NOT. SAT) XI = XI+TS*KIC*ER
        IF (TRACK .AND. ABS(XW) .LT. WMAX) XW = XW+TS*KIPLL*AIMAG(VD)
        TH = TH+TS*DW
        TM = TRV
        IF (LEFT .GT. 1.0E-9) TM = THV
        VM = VM+(1.0-EXP(-TS/TM))*(VABS-VM)
        VH = VH+(1.0-EXP(-TS/THV))*(VABS-VH)
        VF = VF+(1.0-EXP(-TS*2.0*PI*400.0))*(VD-VF)
! one withdrawal per dip, when the voltage returns: restart the slow filter
! at the reference and let it follow fast for the time TWIN
        IF (QUICK .GT. 1.5) THEN
          IF (VH .LT. VDIP) THEN
            VLOW = MIN(VLOW,VH)
            BACK = .NOT.DONE .AND. VH .GT. VLOW+VRISE
            IF (BACK) DONE = .TRUE.
          ELSE
            BACK = .NOT.DONE .AND. VLOW .LT. 8.0
            VLOW = 9.0
            DONE = .FALSE.
          ENDIF
          LEFT = MAX(LEFT-TS,0.0)
          IF (BACK) THEN
            VM = MAX(VM,VREF)
            LEFT = TWIN
          ENDIF
        ENDIF
      ENDIF
      X = (UR(1)+UR(2)+UR(3))/3.0
      DO K = 1,3
        U(K) = VB*(UR(K)-X)
      ENDDO
      RETURN
      END
